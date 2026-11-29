"""
Document API Endpoints
Document upload, management, and analysis
"""

import logging
import os
import uuid
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.deps import audit_middleware, get_current_user, get_current_user_id
from app.core.exceptions import NotFoundError
from app.db.session import get_db
from app.models.audit import AuditAction, create_audit_log
from app.models.document import (
    ComplianceStatus,
    Document,
    DocumentCategory,
    DocumentStatus,
)
from app.models.user import User
from app.schemas.document import (
    DocumentAnalysisResponse,
    DocumentAnalysisResult,
    DocumentCreate,
    DocumentListResponse,
    DocumentResponse,
)
from app.schemas.document import DocumentStatus as SchemaDocumentStatus
from app.schemas.document import DocumentUploadResponse

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("", response_model=DocumentListResponse)
async def list_documents(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    category: Optional[DocumentCategory] = None,
    status: Optional[DocumentStatus] = None,
    search: Optional[str] = None,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """
    List user's documents with filtering and pagination.
    """
    query = db.query(Document).filter(Document.user_id == user_id)

    # Apply filters
    if category:
        query = query.filter(Document.category == category)
    if status:
        query = query.filter(Document.status == status)
    if search:
        # Escape SQL wildcard characters to prevent injection
        escaped_search = (
            search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        )
        safe_pattern = f"%{escaped_search}%"
        query = query.filter(
            Document.title.ilike(safe_pattern, escape="\\")
            | Document.file_name.ilike(safe_pattern, escape="\\")
        )

    # Get total count
    total = query.count()

    # Apply pagination
    offset = (page - 1) * page_size
    documents = (
        query.order_by(Document.created_at.desc()).offset(offset).limit(page_size).all()
    )

    # Calculate stats
    stats = _calculate_document_stats(db, user_id)

    return DocumentListResponse(
        documents=[DocumentResponse(**doc.to_dict()) for doc in documents],
        total=total,
        page=page,
        page_size=page_size,
        stats=stats,
    )


@router.post(
    "", response_model=DocumentUploadResponse, status_code=status.HTTP_202_ACCEPTED
)
async def create_document(
    request: DocumentCreate,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """
    Create a new document from UploadThing URL.
    Triggers background processing with AI analysis via task queue.
    """
    # Create document record
    document = Document(
        user_id=user_id,
        title=request.title or request.file_name.rsplit(".", 1)[0],
        file_name=request.file_name,
        file_size=request.file_size,
        file_type=request.file_type,
        file_url=request.file_url,
        status=DocumentStatus.PENDING,
        tags=request.tags or [],
    )

    db.add(document)
    db.flush()  # Flush to get the document.id without committing

    # Create audit log
    audit = create_audit_log(
        action=AuditAction.DOCUMENT_UPLOAD.value,
        user_id=user_id,
        resource_type="document",
        resource_id=str(document.id),
        details={
            "file_name": document.file_name,
            "file_size": document.file_size,
            "file_type": document.file_type,
        },
    )
    db.add(audit)

    # Commit both document and audit atomically
    db.commit()
    db.refresh(document)

    # Trigger background processing
    from app.services.queue import enqueue_document_task

    enqueue_document_task(str(document.id))

    logger.info(f"Document created and enqueued: {document.id} - {document.title}")

    return DocumentUploadResponse(
        id=str(document.id),
        title=document.title,
        file_name=document.file_name,
        status=SchemaDocumentStatus.PENDING,
        job_id=str(document.id),  # Using doc ID as job ID for now
        message="Document uploaded successfully. AI analysis queued.",
    )


@router.get("/{document_id}", response_model=DocumentResponse)
async def get_document(
    document_id: uuid.UUID,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """
    Get document details by ID.
    """
    document = (
        db.query(Document)
        .filter(Document.id == document_id, Document.user_id == user_id)
        .first()
    )

    if not document:
        raise NotFoundError("Document", str(document_id))

    return DocumentResponse(**document.to_dict())


@router.get("/{document_id}/file")
async def get_document_file(
    document_id: uuid.UUID,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """
    Stream the stored file itself, so the browser can render it.

    Documents are stored with an internal `storage://<key>` URL, which exists to
    confine path resolution to UPLOAD_DIR and to keep the row portable across
    containers. It is not a scheme any browser can fetch, and until this
    endpoint existed nothing served the bytes at all — the PDF viewer was handed
    `storage://...` directly and could only fail with "Failed to load PDF".

    Ownership is enforced the same way as every other document route: the row
    is looked up by id *and* user_id, so a valid token for another account gets
    a 404 rather than someone else's file.
    """
    document = (
        db.query(Document)
        .filter(Document.id == document_id, Document.user_id == user_id)
        .first()
    )

    if not document:
        raise NotFoundError("Document", str(document_id))

    from fastapi.responses import Response

    from app.core.url_guard import UnsafeURLError
    from app.services.extractors import load_document_bytes

    try:
        data = await load_document_bytes(document.file_url)
    except UnsafeURLError as e:
        # The bytes are gone: the container was restarted without durable
        # storage configured. Say so plainly instead of a generic 500 — the
        # cause is operational, and the message names the fix.
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail=str(e),
        )

    # inline so the viewer renders it rather than triggering a download; the
    # filename is still offered for an explicit save.
    return Response(
        content=data,
        media_type=document.file_type or "application/octet-stream",
        headers={
            "Content-Disposition": f'inline; filename="{document.file_name}"',
            "Cache-Control": "private, max-age=300",
        },
    )


async def _cleanup_stored_file(file_url: str) -> None:
    """Best-effort removal of locally cached and durable object storage files."""
    from app.core.url_guard import (
        UnsafeURLError,
        is_internal_storage_url,
        resolve_storage_path,
        storage_key_from_url,
    )
    from app.services import object_storage

    if not file_url or not is_internal_storage_url(file_url):
        return

    try:
        key = storage_key_from_url(file_url)
        await object_storage.delete_object(key)
    except UnsafeURLError as exc:
        logger.debug("Skipping durable cleanup for %s: %s", file_url, exc)

    try:
        local_path = resolve_storage_path(file_url)
        os.unlink(local_path)
    except (UnsafeURLError, OSError):
        pass


@router.delete("/{document_id}")
async def delete_document(
    document_id: uuid.UUID,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """
    Delete a document and all associated data.
    """
    document = (
        db.query(Document)
        .filter(Document.id == document_id, Document.user_id == user_id)
        .first()
    )

    if not document:
        raise NotFoundError("Document", str(document_id))

    file_url = document.file_url

    # Create audit log before deletion
    audit = create_audit_log(
        action=AuditAction.DOCUMENT_DELETE.value,
        user_id=user_id,
        resource_type="document",
        resource_id=str(document_id),
        details={"file_name": document.file_name},
    )
    db.add(audit)

    # Delete document (cascade will handle embeddings)
    db.delete(document)
    db.commit()

    await _cleanup_stored_file(file_url)

    logger.info(f"Document deleted: {document_id}")

    return {"success": True, "message": "Document deleted successfully"}


@router.get("/{document_id}/analysis", response_model=DocumentAnalysisResponse)
async def get_document_analysis(
    document_id: uuid.UUID,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """
    Get AI analysis results for a document.
    """
    document = (
        db.query(Document)
        .filter(Document.id == document_id, Document.user_id == user_id)
        .first()
    )

    if not document:
        raise NotFoundError("Document", str(document_id))

    if document.status != DocumentStatus.COMPLETED:
        return DocumentAnalysisResponse(
            document_id=str(document.id), status=document.status.value, analysis=None
        )

    analysis = DocumentAnalysisResult(
        category=document.category.value if document.category else None,
        subcategory=document.subcategory,
        classification_confidence=document.classification_confidence,
        summary=document.summary,
        key_points=document.key_points or [],
        safety_score=document.safety_score,
        compliance_status=(
            document.compliance_status.value if document.compliance_status else None
        ),
        hazards_detected=document.hazards_detected or [],
        safety_recommendations=document.safety_recommendations or [],
        entities={
            k: v if isinstance(v, list) else []
            for k, v in (document.entities or {}).items()
        },
    )

    return DocumentAnalysisResponse(
        document_id=str(document.id), status="completed", analysis=analysis
    )


@router.post("/{document_id}/reanalyze", status_code=status.HTTP_202_ACCEPTED)
async def reanalyze_document(
    document_id: uuid.UUID,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """
    Trigger re-analysis of a document.
    """
    document = (
        db.query(Document)
        .filter(Document.id == document_id, Document.user_id == user_id)
        .first()
    )

    if not document:
        raise NotFoundError("Document", str(document_id))

    # Reset status and clear stale errors before re-queuing
    document.status = DocumentStatus.PENDING
    document.processing_error = None
    db.commit()

    # Trigger reprocessing
    from app.services.queue import enqueue_document_task

    enqueue_document_task(str(document.id))

    return {"success": True, "message": "Document reanalysis queued"}


def _calculate_document_stats(db: Session, user_id: str) -> dict:
    """Calculate aggregated statistics for user's documents"""
    # Category distribution
    category_counts = (
        db.query(Document.category, func.count(Document.id))
        .filter(Document.user_id == user_id, Document.category.isnot(None))
        .group_by(Document.category)
        .all()
    )

    by_category = {
        cat.value if cat else "other": count for cat, count in category_counts
    }

    # Status distribution
    status_counts = (
        db.query(Document.status, func.count(Document.id))
        .filter(Document.user_id == user_id)
        .group_by(Document.status)
        .all()
    )

    by_status = {
        status.value if status else "unknown": count for status, count in status_counts
    }

    # Average safety score
    avg_score = (
        db.query(func.avg(Document.safety_score))
        .filter(Document.user_id == user_id, Document.safety_score.isnot(None))
        .scalar()
    )

    return {
        "by_category": by_category,
        "by_status": by_status,
        "avg_safety_score": round(avg_score, 2) if avg_score else None,
    }

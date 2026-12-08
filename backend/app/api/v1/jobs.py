"""
Jobs API Endpoints
Background job status tracking.
"""

import logging
import uuid
from datetime import timezone
from typing import Dict

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user_id, get_owned_or_404
from app.db.session import get_db
from app.models.document import Document, DocumentStatus
from app.schemas.common import JobStatusResponse

logger = logging.getLogger(__name__)

router = APIRouter()

_ACTIVE_STATUSES = [
    DocumentStatus.PENDING,
    DocumentStatus.PROCESSING,
    DocumentStatus.ANALYZING,
]

_JOB_STATUS_META: Dict[DocumentStatus, tuple[str, int]] = {
    DocumentStatus.PENDING: ("pending", 0),
    DocumentStatus.PROCESSING: ("processing", 30),
    DocumentStatus.ANALYZING: ("processing", 70),
    DocumentStatus.COMPLETED: ("completed", 100),
    DocumentStatus.FAILED: ("failed", 0),
}


@router.get("/{job_id}", response_model=JobStatusResponse)
async def get_job_status(
    job_id: uuid.UUID,
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """
    Get status of a background processing job.
    Currently jobs are tracked via document ID.
    """
    document = get_owned_or_404(db, Document, job_id, user_id, "Job")
    job_status, progress = _JOB_STATUS_META.get(document.status, ("unknown", 0))

    result = None
    if document.status == DocumentStatus.COMPLETED:
        result = {
            "document_id": str(document.id),
            "category": document.category.value if document.category else None,
            "safety_score": document.safety_score,
            "summary_preview": document.summary[:200] if document.summary else None,
        }

    return JobStatusResponse(
        job_id=str(document.id),
        status=job_status,
        progress=progress,
        result=result,
        error=document.processing_error,
        created_at=document.created_at,
        updated_at=document.updated_at,
        completed_at=document.processed_at,
    )


@router.get("")
async def list_active_jobs(
    user_id: str = Depends(get_current_user_id), db: Session = Depends(get_db)
):
    """List all active (non-completed) processing jobs."""
    active_docs = (
        db.query(Document)
        .filter(
            Document.user_id == user_id,
            Document.status.in_(_ACTIVE_STATUSES),
        )
        .order_by(Document.created_at.desc())
        .all()
    )

    return {
        "jobs": [
            {
                "job_id": str(doc.id),
                "document_title": doc.title,
                "status": doc.status.value,
                "progress": _JOB_STATUS_META.get(doc.status, ("unknown", 0))[1],
                "created_at": doc.created_at.replace(tzinfo=timezone.utc).isoformat(),
            }
            for doc in active_docs
        ],
        "count": len(active_docs),
    }

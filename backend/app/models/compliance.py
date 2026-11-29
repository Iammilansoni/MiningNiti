"""
Compliance Audit Models
Regulatory compliance auto-auditor: cross-references operational documents
against regulatory documents (MSHA/OSHA/EPA/DGMS) to produce per-clause
compliance matrices with citations.
"""

import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from sqlalchemy import JSON, DateTime
from sqlalchemy import Enum as SQLEnum
from sqlalchemy import Float, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB as PG_JSONB
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

JSONB = JSON().with_variant(PG_JSONB, "postgresql")

from app.models.base import Base, TimestampMixin, UUIDMixin

if TYPE_CHECKING:
    from app.models.document import Document


class AuditStatus(str, Enum):
    """Compliance audit processing status"""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class ComplianceAudit(Base, UUIDMixin, TimestampMixin):
    """
    A compliance audit that cross-references one regulatory document
    against a set of operational documents.
    """

    __tablename__ = "compliance_audits"

    # Owner
    user_id: Mapped[str] = mapped_column(
        String(255),
        ForeignKey("users.clerk_user_id"),
        nullable=False,
        index=True,
    )

    title: Mapped[str] = mapped_column(String(500), nullable=False)

    # The regulatory document being audited against
    regulation_doc_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("documents.id"),
        nullable=False,
    )

    # List of operational document UUIDs being audited
    operational_doc_ids: Mapped[List[str]] = mapped_column(
        JSONB, nullable=False, default=list
    )

    # Status
    status: Mapped[AuditStatus] = mapped_column(
        SQLEnum(AuditStatus),
        default=AuditStatus.PENDING,
        nullable=False,
        index=True,
    )

    # Aggregate stats
    total_clauses: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    processed_clauses: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    compliant_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    gap_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    missing_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    # Clauses excluded from scoring as pure definitions/gazette-masthead/
    # table-of-contents content — see clause_filter.py. Counted separately
    # from missing_count because they were never a real compliance gap, and
    # excluded from overall_score's denominator for the same reason.
    not_applicable_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    overall_score: Mapped[Optional[float]] = mapped_column(
        Float, nullable=True
    )  # 0-100, excludes not_applicable

    processing_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    # Relationships
    rows: Mapped[List["ComplianceMatrixRow"]] = relationship(
        "ComplianceMatrixRow",
        back_populates="audit",
        cascade="all, delete-orphan",
    )
    regulation_doc: Mapped["Document"] = relationship(
        "Document",
        foreign_keys=[regulation_doc_id],
    )

    def __repr__(self):
        return f"<ComplianceAudit {self.title[:50]}... status={self.status.value}>"

    def to_dict(self):
        return {
            "id": str(self.id),
            "title": self.title,
            "regulation_doc_id": str(self.regulation_doc_id),
            "operational_doc_ids": [str(d) for d in (self.operational_doc_ids or [])],
            "status": self.status.value if self.status else None,
            "total_clauses": self.total_clauses,
            "processed_clauses": self.processed_clauses,
            "compliant_count": self.compliant_count,
            "gap_count": self.gap_count,
            "missing_count": self.missing_count,
            "not_applicable_count": self.not_applicable_count,
            "overall_score": self.overall_score,
            "processing_error": self.processing_error,
            "completed_at": (
                self.completed_at.replace(tzinfo=timezone.utc).isoformat()
                if self.completed_at
                else None
            ),
            "created_at": (
                self.created_at.replace(tzinfo=timezone.utc).isoformat()
                if self.created_at
                else None
            ),
        }


class ComplianceMatrixRow(Base, UUIDMixin):
    """
    A single row in the compliance matrix: one regulation clause
    assessed against operational document evidence.
    """

    __tablename__ = "compliance_matrix_rows"

    audit_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("compliance_audits.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    clause_index: Mapped[int] = mapped_column(Integer, nullable=False)
    clause_text: Mapped[str] = mapped_column(Text, nullable=False)
    section_title: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)

    # compliant | gap | missing | not_applicable
    status: Mapped[str] = mapped_column(String(50), nullable=False)
    assessment: Mapped[str] = mapped_column(Text, nullable=False)  # LLM explanation
    confidence: Mapped[float] = mapped_column(Float, nullable=False)  # 0.0-1.0

    # Evidence chunks that informed the assessment
    evidence_chunks: Mapped[Optional[List[Dict[str, Any]]]] = mapped_column(
        JSONB, nullable=True
    )
    # Structure: [{"chunk_text": "...", "document_title": "...",
    #              "page_numbers": [12,13], "relevance_score": 0.87}]

    recommendations: Mapped[Optional[List[str]]] = mapped_column(
        JSONB, nullable=True
    )  # list of strings

    # Relationship
    audit: Mapped["ComplianceAudit"] = relationship(
        "ComplianceAudit", back_populates="rows"
    )

    def __repr__(self):
        return f"<ComplianceMatrixRow clause={self.clause_index} status={self.status}>"

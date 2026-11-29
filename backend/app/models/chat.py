"""
Chat Models
Chat sessions and messages with RAG context
"""

import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB as PG_JSONB
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

JSONB = JSON().with_variant(PG_JSONB, "postgresql")

from app.models.base import Base, TimestampMixin, UUIDMixin

if TYPE_CHECKING:
    from app.models.user import User


class ChatSession(Base, UUIDMixin, TimestampMixin):
    """
    Chat session for grouping related messages.
    Each session maintains context for the conversation.
    """

    __tablename__ = "chat_sessions"

    # Owner
    user_id: Mapped[str] = mapped_column(
        String(255), ForeignKey("users.clerk_user_id"), nullable=False, index=True
    )

    # Session info
    title: Mapped[str] = mapped_column(String(500), nullable=False, default="New Chat")

    # Context - selected documents for this session
    document_context: Mapped[Optional[List[str]]] = mapped_column(
        JSONB, default=list
    )  # List of document IDs

    # Custom prompt if set
    system_prompt: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Metadata
    metadata_: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        "metadata", JSONB, default=dict
    )

    # Relationships
    user: Mapped["User"] = relationship("User", back_populates="chat_sessions")
    messages: Mapped[List["ChatMessage"]] = relationship(
        "ChatMessage",
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="ChatMessage.created_at",
    )

    @property
    def message_count(self) -> int:
        return len(self.messages)

    def __repr__(self):
        return f"<ChatSession {self.title[:30]}...>"

    def to_dict(self):
        """Convert to dictionary for API responses"""
        return {
            "id": str(self.id),
            "title": self.title,
            "message_count": self.message_count,
            "document_context": self.document_context,
            "created_at": (
                self.created_at.replace(tzinfo=timezone.utc).isoformat()
                if self.created_at
                else None
            ),
            "updated_at": (
                self.updated_at.replace(tzinfo=timezone.utc).isoformat()
                if self.updated_at
                else None
            ),
        }


class ChatMessage(Base, UUIDMixin):
    """
    Individual chat message with RAG source citations.
    """

    __tablename__ = "chat_messages"

    # Parent session
    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("chat_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # Message content
    role: Mapped[str] = mapped_column(
        String(20), nullable=False
    )  # "user" or "assistant"
    content: Mapped[str] = mapped_column(Text, nullable=False)

    # RAG sources - documents/chunks used for this response
    sources: Mapped[Optional[List[Dict[str, Any]]]] = mapped_column(JSONB, default=[])
    # Structure:
    # [
    #   {
    #     "document_id": "uuid",
    #     "document_title": "Safety Manual",
    #     "chunk_text": "...",
    #     "relevance_score": 0.95,
    #     "page": 5
    #   }
    # ]

    # AI metadata
    model_used: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    tokens_used: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSONB, nullable=True
    )  # {"input": 100, "output": 50}
    response_time_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # Timestamp
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, nullable=False
    )

    # Relationships
    session: Mapped["ChatSession"] = relationship(
        "ChatSession", back_populates="messages"
    )

    def __repr__(self):
        return f"<ChatMessage {self.role}: {self.content[:30]}...>"

    def to_dict(self):
        """Convert to dictionary for API responses"""
        return {
            "id": str(self.id),
            "role": self.role,
            "content": self.content,
            "sources": self.sources,
            "created_at": (
                self.created_at.replace(tzinfo=timezone.utc).isoformat()
                if self.created_at
                else None
            ),
        }

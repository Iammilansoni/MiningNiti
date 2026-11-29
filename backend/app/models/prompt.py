"""
Custom Prompt Model
User-defined AI prompts for specialized mining document analysis
"""

import uuid
from datetime import timezone
from typing import TYPE_CHECKING, Optional

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDMixin

if TYPE_CHECKING:
    from app.models.user import User


class CustomPrompt(Base, UUIDMixin, TimestampMixin):
    """
    User-defined custom prompts for AI analysis.
    Allows users to save specialized prompts for safety reviews,
    compliance checks, equipment inspections, etc.
    """

    __tablename__ = "custom_prompts"

    # Owner
    user_id: Mapped[str] = mapped_column(
        String(255), ForeignKey("users.clerk_user_id"), nullable=False, index=True
    )

    # Prompt info
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    prompt_text: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Category/type for UI grouping
    category: Mapped[Optional[str]] = mapped_column(
        String(100), nullable=True
    )  # e.g., "safety", "compliance", "equipment"

    # Whether this is a default/system prompt
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Usage tracking
    use_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    # Relationships
    user: Mapped["User"] = relationship("User", back_populates="custom_prompts")

    def __repr__(self):
        return f"<CustomPrompt {self.name}>"

    def to_dict(self):
        """Convert to dictionary for API responses"""
        return {
            "id": str(self.id),
            "name": self.name,
            "prompt": self.prompt_text,
            "description": self.description,
            "category": self.category,
            "is_default": self.is_default,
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

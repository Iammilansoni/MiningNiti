"""
User Profile API Endpoints
User profile management endpoints.
"""

import logging
from typing import List, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User

logger = logging.getLogger(__name__)

router = APIRouter()


class UserProfileResponse(BaseModel):
    """User profile response."""

    model_config = ConfigDict(from_attributes=True)

    clerk_user_id: str
    email: Optional[str] = None
    full_name: Optional[str] = None
    avatar_url: Optional[str] = None
    company_name: Optional[str] = None
    company_role: Optional[str] = None
    industry_focus: Optional[List[str]] = None
    mine_sites: Optional[List[str]] = None
    is_active: bool = True


class UserProfileUpdate(BaseModel):
    """User profile update request."""

    full_name: Optional[str] = None
    company_name: Optional[str] = None
    company_role: Optional[str] = None
    industry_focus: Optional[List[str]] = None
    mine_sites: Optional[List[str]] = None


@router.get("/profile", response_model=UserProfileResponse)
async def get_user_profile(
    user: User = Depends(get_current_user),
):
    """
    Get the current user's profile.
    Creates the user record on first access if it doesn't exist.
    """
    return UserProfileResponse.model_validate(user)


@router.put("/profile", response_model=UserProfileResponse)
async def update_user_profile(
    request: UserProfileUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Update the current user's profile."""
    for field, value in request.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(user, field, value)

    db.commit()
    db.refresh(user)

    logger.info(f"User profile updated: {user.clerk_user_id[:12]}")
    return UserProfileResponse.model_validate(user)

"""
API Dependencies
Shared FastAPI auth, user provisioning, and tenant-scoped lookup helpers.
"""

import hashlib
import logging
from typing import Any, Sequence, Type, TypeVar

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import AuthenticationError, NotFoundError
from app.core.security import extract_user_id, verify_jwt_token
from app.db.session import get_db
from app.models.user import User

logger = logging.getLogger(__name__)

_ModelT = TypeVar("_ModelT")

# Security scheme
security = HTTPBearer()


def _anonymize_user_id(user_id: str) -> str:
    """Create a truncated hash of user_id for safe logging."""
    return hashlib.sha256(user_id.encode()).hexdigest()[:12]


def _ensure_user_row(db: Session, user_id: str) -> None:
    """
    Ensure a `users` row exists for this Clerk user.

    Child tables carry a foreign key to `users.clerk_user_id`, and a valid Clerk
    JWT does not guarantee a mirrored row already exists in PostgreSQL.
    """
    exists = db.query(User.id).filter(User.clerk_user_id == user_id).first() is not None
    if exists:
        return

    db.add(User(clerk_user_id=user_id, is_active=True))
    try:
        db.commit()
        logger.info(f"Provisioned user row for {_anonymize_user_id(user_id)}")
    except IntegrityError:
        # Concurrent first-login request won the insert race; roll back cleanly.
        db.rollback()


async def get_current_user_id(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db),
) -> str:
    """
    Verify JWT and return the Clerk user ID, ensuring the backing `users` row exists.
    """
    payload = await verify_jwt_token(credentials.credentials)
    user_id = extract_user_id(payload)
    _ensure_user_row(db, user_id)
    return user_id


async def get_current_user(
    user_id: str = Depends(get_current_user_id), db: Session = Depends(get_db)
) -> User:
    """Return the authenticated User ORM row (already provisioned by get_current_user_id)."""
    user = db.query(User).filter(User.clerk_user_id == user_id).first()
    if not user:
        raise AuthenticationError("User account record is unavailable")
    return user


def get_owned_or_404(
    db: Session,
    model: Type[_ModelT],
    record_id: Any,
    user_id: str,
    resource: str,
    *,
    include_id_in_error: bool = True,
    options: Sequence[Any] = (),
) -> _ModelT:
    """Fetch a tenant-owned row by ID or raise 404 without leaking existence across users."""
    query = db.query(model).filter(
        getattr(model, "id") == record_id,
        getattr(model, "user_id") == user_id,
    )
    if options:
        query = query.options(*options)
    row = query.first()
    if not row:
        raise NotFoundError(resource, str(record_id) if include_id_in_error else "")
    return row

"""Demo workspace seeding API endpoint."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user_id
from app.db.session import get_db
from app.services.demo_seed import seed_demo_workspace

router = APIRouter()


@router.post("/seed")
async def seed_demo(
    user_id: str = Depends(get_current_user_id),
    db: Session = Depends(get_db),
):
    """Idempotently populate starter mining documents for an empty workspace."""
    return await seed_demo_workspace(db, user_id)

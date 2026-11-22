from fastapi import APIRouter

from app.deps import DB, UserId
from app.schemas import FactType, fact_out
from app.services import changes, facts

router = APIRouter(prefix="/facts", tags=["facts"])


@router.get("/{fact_type}/{fact_id}/history")
def fact_history(db: DB, user_id: UserId, fact_type: FactType, fact_id: int) -> list[dict]:
    """Every version, oldest first."""
    fact = facts.get_owned(db, user_id, fact_type, fact_id)
    return [fact_out(version) for version in facts.lineage(db, fact)]


@router.patch("/{fact_type}/{fact_id}")
def edit_fact(db: DB, user_id: UserId, fact_type: FactType, fact_id: int, body: dict) -> dict:
    new = changes.edit_fact(db, user_id, fact_type, fact_id, body)
    db.commit()
    return fact_out(new)

from typing import Literal

from fastapi import APIRouter
from sqlalchemy import select

from app.deps import DB, UserId
from app.errors import Refused
from app.models import Conflict
from app.schemas import ConflictOut, ResolveIn, fact_out
from app.services import audit, changes, conflicts, facts

router = APIRouter(prefix="/conflicts", tags=["conflicts"])


def conflict_out(db, row: Conflict) -> dict | None:
    a, b = conflicts.sides(db, row)
    if a is None or b is None:
        return None
    columns = ("id", "fact_type", "field", "status", "resolution", "created_at", "resolved_at")
    return {**{name: getattr(row, name) for name in columns}, "fact_a": fact_out(a), "fact_b": fact_out(b)}


@router.get("", response_model=list[ConflictOut])
def list_conflicts(db: DB, user_id: UserId, status: Literal["open", "resolved"] | None = None):
    query = select(Conflict).where(Conflict.user_id == user_id)
    if status:
        query = query.where(Conflict.status == status)
    rows = db.scalars(query.order_by(Conflict.id.desc())).all()
    return [shown for row in rows if (shown := conflict_out(db, row))]


@router.post("/{conflict_id}/resolve", response_model=ConflictOut)
def resolve_conflict(db: DB, user_id: UserId, conflict_id: int, body: ResolveIn):
    row = db.scalar(
        select(Conflict).where(Conflict.id == conflict_id, Conflict.user_id == user_id).with_for_update()
    )
    if not row:
        raise Refused(404, "Conflict not found")
    if row.status == "resolved":
        raise Refused(409, "This conflict is already resolved")
    sides = {"a": row.fact_a_id, "b": row.fact_b_id}
    a, b = [
        facts.latest(db, facts.get_owned(db, user_id, row.fact_type, fact_id)) for fact_id in sides.values()
    ]
    if a is None or b is None:
        raise Refused(409, "One of the two facts has changed since. Reload the page")

    before = {"fact_a_id": a.id, "fact_b_id": b.id}
    if body.resolution == "edited":
        edit = body.edit
        if not edit or edit.type != row.fact_type or edit.id not in (a.id, b.id):
            raise Refused(422, "edit must change one of the two conflicting facts")
        edited, other = (a, b) if edit.id == a.id else (b, a)
        changed = facts.parse_changes(edit.type, edit.changes)
        if not changed:
            raise Refused(422, "edit has no changes")
        conflicts.close(row, "edited")
        db.flush()
        # The user gave the right value, so the other version of it leaves memory.
        changes.retire(db, other, "fact.conflict_retired")
        new = changes.apply_edit(db, edited, changed, "user_edit")
        if edited is a:
            row.fact_a_id = new.id
        else:
            row.fact_b_id = new.id
    else:
        conflicts.close(row, body.resolution)
        db.flush()
        if body.resolution != "both_valid":
            changes.retire(db, b if body.resolution == "a" else a, "fact.conflict_retired")
    audit.record(db, user_id, "user", "conflict.resolved", "conflict", row.id, before, {"resolution": body.resolution})
    db.commit()
    return conflict_out(db, row)

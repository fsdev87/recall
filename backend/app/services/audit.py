"""Writes to audit_log. The caller commits."""

import uuid

from fastapi.encoders import jsonable_encoder
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditLog


def record(
    db: Session,
    user_id: uuid.UUID,
    actor: str,
    action: str,
    target_type: str,
    target_id: int | None,
    before: dict | None = None,
    after: dict | None = None,
) -> None:
    db.add(
        AuditLog(
            user_id=user_id,
            actor=actor,
            action=action,
            target_type=target_type,
            target_id=target_id,
            before=jsonable_encoder(before),
            after=jsonable_encoder(after),
        )
    )


def latest(db: Session, user_id: uuid.UUID, target_type: str, target_id: int, *actions: str) -> AuditLog | None:
    return db.scalar(
        select(AuditLog)
        .where(
            AuditLog.user_id == user_id,
            AuditLog.target_type == target_type,
            AuditLog.target_id == target_id,
            AuditLog.action.in_(actions),
        )
        .order_by(AuditLog.id.desc())
        .limit(1)
    )

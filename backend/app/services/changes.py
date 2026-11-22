"""What follows from a change to confirmed memory: conflicts, proposals and suggestions, in one place."""

import uuid

from sqlalchemy.orm import Session

from app.errors import Refused
from app.models import Place
from app.services import audit, conflicts, corrections, facts, suggestions
from app.services.review import Committed


def after_commit(db: Session, done: Committed) -> None:
    """SPEC 6.5: runs in the commit's transaction."""
    touched = {facts.key(fact): fact for fact in [*done.confirmed, *done.retired]}
    for fact in touched.values():
        conflicts.follow(db, fact)
        suggestions.sync(db, fact)
    conflicts.detect(db, done.entry.user_id, done.confirmed)
    corrections.propose_status_updates(db, done.entry)


def apply_edit(db: Session, fact, changes: dict, reason: str, actor: str = "user"):
    """A new version of a confirmed fact, and everything that follows from it."""
    new = facts.new_version(db, fact, changes, reason, actor)
    if new.id == fact.id:
        return new
    conflicts.follow(db, new)
    suggestions.sync(db, new)
    if isinstance(new, Place):
        return new
    conflicts.detect(db, new.user_id, [new])
    return new


def edit_fact(db: Session, user_id: uuid.UUID, fact_type: str, fact_id: int, raw_changes: dict):
    changes = facts.parse_changes(fact_type, raw_changes)
    fact = facts.get_owned(db, user_id, fact_type, fact_id, lock=True)
    if fact.status == "pending":
        raise Refused(409, "This fact is still waiting for review. Edit it on the review screen")
    live = facts.latest(db, fact) if fact.status == "confirmed" else None
    if live is None or live.id != fact.id:
        raise Refused(409, "This fact has changed since. Reload it and try again")
    return apply_edit(db, fact, changes, "user_edit")


def retire(db: Session, fact, action: str) -> None:
    """Take a fact out of memory without a successor. It stays in the history."""
    before = facts.snapshot(fact)
    fact.status = "superseded"
    db.flush()
    audit.record(db, fact.user_id, "user", action, facts.TYPE_OF[type(fact)], fact.id, before=before)
    conflicts.follow(db, fact)
    suggestions.sync(db, fact)

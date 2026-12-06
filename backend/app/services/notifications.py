"""F6 reminder notifications (A4): due and overdue promises, upcoming plans, birthdays.

Computed by code from confirmed, current facts. Each (fact, reason, day) is stored once in
`notifications`, so a reminder is shown and emailed at most once. Nothing here touches the calendar.
"""

import datetime as dt
import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Commitment, Event, ImportantDate, Notification
from app.services import dates, facts

DUE_SOON_DAYS = 2
EVENT_SOON_DAYS = 1
BIRTHDAY_DAYS = 7


def due(db: Session, user_id: uuid.UUID, today: dt.date | None = None) -> list[dict]:
    """What deserves a reminder today. Pure code: dates are compared, never guessed."""
    today = today or dates.today()
    found = []
    for c in db.scalars(
        select(Commitment).where(
            Commitment.user_id == user_id, facts.current(Commitment), Commitment.state == "open",
            Commitment.due_date.is_not(None), Commitment.due_date <= today + dt.timedelta(days=DUE_SOON_DAYS),
        )
    ):
        kind = "overdue" if c.due_date < today else "due_soon"
        who = f" ({c.counterpart.display_name})" if c.counterpart else ""
        when = "was due" if kind == "overdue" else "is due"
        found.append({
            "key": f"commitment:{c.id}:{kind}:{c.due_date.isoformat()}",  # once per deadline and reason
            "kind": kind, "title": f"{c.description}{who} {when} {c.due_date.isoformat()}",
            "due_date": c.due_date, "fact_type": "commitment", "fact_id": c.id,
        })
    for e in db.scalars(
        select(Event).where(
            Event.user_id == user_id, facts.current(Event), Event.modality.in_(("planned", "tentative")),
            Event.event_date >= today, Event.event_date <= today + dt.timedelta(days=EVENT_SOON_DAYS),
        )
    ):
        maybe = " (maybe)" if e.modality == "tentative" else ""
        found.append({
            "key": f"event:{e.id}:soon:{e.event_date.isoformat()}", "kind": "event_soon",
            "title": f"{e.description}{maybe} on {e.event_date.isoformat()}", "due_date": e.event_date,
            "fact_type": "event", "fact_id": e.id,
        })
    for d in db.scalars(select(ImportantDate).where(ImportantDate.user_id == user_id, facts.current(ImportantDate))):
        if not (d.person and d.month and d.day):
            continue
        for offset in range(BIRTHDAY_DAYS + 1):
            day = today + dt.timedelta(days=offset)
            if (day.month, day.day) == (d.month, d.day):
                found.append({
                    "key": f"important_date:{d.id}:{day.isoformat()}", "kind": "birthday",
                    "title": f"{d.person.display_name}'s {d.kind.replace('_', ' ')} on {day.isoformat()}",
                    "due_date": day, "fact_type": "important_date", "fact_id": d.id,
                })
                break
    return found


def sync(db: Session, user_id: uuid.UUID, today: dt.date | None = None) -> list[Notification]:
    """Store new reminders (once each) and return the unread ones, soonest first."""
    known = set(db.scalars(select(Notification.key).where(Notification.user_id == user_id)))
    for item in due(db, user_id, today):
        if item["key"] in known:
            continue
        try:
            with db.begin_nested():  # a savepoint: a duplicate from a parallel request loses only itself
                db.add(Notification(user_id=user_id, **item))
        except IntegrityError:
            pass
    db.commit()
    return list(
        db.scalars(
            select(Notification)
            .where(Notification.user_id == user_id, Notification.read_at.is_(None))
            .order_by(Notification.due_date.asc().nulls_last(), Notification.id)
        )
    )

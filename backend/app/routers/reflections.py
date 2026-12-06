"""F7 weekly reflections (D90) and F6 reminder notifications."""

import datetime as dt
import hmac

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from app.config import get_settings
from app.deps import DB, UserId
from app.models import Notification, Reflection, User
from app.services import dates, mailer, notifications, reflection

router = APIRouter(tags=["reflections"])


class ReflectionOut(BaseModel):
    id: int
    week_start: dt.date
    content: dict
    model: str | None
    prompt_version: str | None
    emailed_at: dt.datetime | None
    created_at: dt.datetime

    model_config = {"from_attributes": True}


class ReflectionIn(BaseModel):
    week_start: dt.date | None = None  # any day of the week; default: the last full week


class NotificationOut(BaseModel):
    id: int
    kind: str
    title: str
    due_date: dt.date | None
    fact_type: str | None
    fact_id: int | None
    created_at: dt.datetime

    model_config = {"from_attributes": True}


@router.get("/reflections", response_model=list[ReflectionOut])
def list_reflections(db: DB, user_id: UserId):
    return db.scalars(
        select(Reflection).where(Reflection.user_id == user_id).order_by(Reflection.week_start.desc()).limit(52)
    ).all()


@router.post("/reflections", response_model=ReflectionOut)
def build_reflection(db: DB, user_id: UserId, body: ReflectionIn | None = None):
    week = (body.week_start if body and body.week_start else None) or reflection.last_full_week()
    if reflection.week_of(week) > reflection.week_of(dates.today()):
        raise HTTPException(422, "That week has not started yet")
    return reflection.build(db, user_id, week)


@router.post("/reflections/{reflection_id}/email", response_model=ReflectionOut)
def email_reflection(db: DB, user_id: UserId, reflection_id: int):
    row = db.get(Reflection, reflection_id)
    if row is None or row.user_id != user_id:
        raise HTTPException(404, "No such reflection")
    user = db.get(User, user_id)
    if not user or not user.email:
        raise HTTPException(409, "Your account has no email address")
    _send_reflection(row, user)
    db.commit()
    return row


def _send_reflection(row: Reflection, user: User) -> None:
    try:
        mailer.send(user.email, f"Your week in Recall ({row.week_start.isoformat()})",
                    reflection.as_text(row.content, get_settings().public_app_url))
    except mailer.MailOff:
        raise HTTPException(503, "Email is not set up on this server; the reflection is shown in the app") from None
    row.emailed_at = dt.datetime.now(dt.timezone.utc)


@router.get("/notifications", response_model=list[NotificationOut])
def list_notifications(db: DB, user_id: UserId):
    return notifications.sync(db, user_id)


@router.post("/notifications/{notification_id}/read", status_code=204)
def read_notification(db: DB, user_id: UserId, notification_id: int):
    row = db.get(Notification, notification_id)
    if row is None or row.user_id != user_id:
        raise HTTPException(404, "No such notification")
    row.read_at = row.read_at or dt.datetime.now(dt.timezone.utc)
    db.commit()


@router.post("/notifications/read-all", status_code=204)
def read_all(db: DB, user_id: UserId):
    now = dt.datetime.now(dt.timezone.utc)
    for row in db.scalars(select(Notification).where(Notification.user_id == user_id, Notification.read_at.is_(None))):
        row.read_at = now
    db.commit()


# ---------- Scheduled jobs (GitHub Actions calls these; .github/workflows/jobs.yml) ----------


def _check_jobs_secret(secret: str | None) -> None:
    expected = get_settings().jobs_secret
    if not expected or not secret or not hmac.compare_digest(secret, expected):
        raise HTTPException(403, "Not allowed")


@router.post("/jobs/weekly-reflections")
def weekly_job(db: DB, x_jobs_secret: str | None = Header(default=None)):
    """Builds last week's reflection for every user who asked for the email, and sends it once."""
    _check_jobs_secret(x_jobs_secret)
    sent = built = 0
    week = reflection.last_full_week()
    for user in db.scalars(select(User).where(User.email.is_not(None))).all():
        if not (user.settings or {}).get("reflection_email"):
            continue
        row = reflection.build(db, user.id, week)
        built += 1
        if row.emailed_at is None and row.content["sections"]:
            try:
                _send_reflection(row, user)
                sent += 1
            except HTTPException:
                pass
            db.commit()
    return {"week_start": week.isoformat(), "built": built, "emailed": sent}


@router.post("/jobs/reminders")
def reminders_job(db: DB, x_jobs_secret: str | None = Header(default=None)):
    """Stores today's reminders for every user and emails new ones to those who asked."""
    _check_jobs_secret(x_jobs_secret)
    emailed = 0
    for user in db.scalars(select(User)).all():
        unread = notifications.sync(db, user.id)
        fresh = [n for n in unread if n.emailed_at is None]
        if not (fresh and user.email and (user.settings or {}).get("reminder_email")):
            continue
        body = "\n".join(f"- {n.title}" for n in fresh) + f"\n\nOpen Recall: {get_settings().public_app_url}/commitments"
        try:
            mailer.send(user.email, f"Recall reminders ({len(fresh)})", body)
        except mailer.MailOff:
            break
        now = dt.datetime.now(dt.timezone.utc)
        for n in fresh:
            n.emailed_at = now
        db.commit()
        emailed += 1
    return {"emailed_users": emailed}

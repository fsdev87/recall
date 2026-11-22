import datetime as dt
import logging
import uuid
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.config import get_settings
from app.db import get_db
from app.models import Entry, Event
from app.schemas import EntryOut, TextEntryIn
from app.services import calendar, ingest
from app.services.people import delete_orphans

router = APIRouter(prefix="/entries", tags=["entries"])
log = logging.getLogger("recall.entries")
DB = Annotated[Session, Depends(get_db)]

MAX_AUDIO_BYTES = 25 * 1024 * 1024  # Groq free-tier limit
AUDIO_SUFFIXES = {".flac", ".mp3", ".mp4", ".mpeg", ".mpga", ".m4a", ".ogg", ".wav", ".webm"}
# Browser recordings often arrive as "blob", with only a content type to go on.
CONTENT_TYPES = {
    "audio/webm": ".webm", "video/webm": ".webm", "audio/ogg": ".ogg", "audio/flac": ".flac",
    "audio/mp4": ".m4a", "audio/x-m4a": ".m4a", "video/mp4": ".mp4",
    "audio/mpeg": ".mp3", "audio/wav": ".wav", "audio/x-wav": ".wav", "audio/wave": ".wav",
}
LOADED = (
    selectinload(Entry.events).selectinload(Event.people),
    selectinload(Entry.events).selectinload(Event.place),
    selectinload(Entry.places),
    selectinload(Entry.promises),
    selectinload(Entry.wishes),
    selectinload(Entry.birthdays),
)


def _recorded_at(value: dt.datetime | None) -> dt.datetime:
    """Stored in UTC. A value without an offset is taken to be in APP_TIMEZONE."""
    if value is None:
        return dt.datetime.now(dt.timezone.utc)
    if value.tzinfo is None:
        value = value.replace(tzinfo=get_settings().tz)
    return value.astimezone(dt.timezone.utc)


def _load(db: Session, entry_id: int) -> Entry:
    query = select(Entry).where(Entry.id == entry_id, Entry.user_id == get_settings().demo_user_id)
    entry = db.scalar(query.options(*LOADED))
    if not entry:
        raise HTTPException(404, "Entry not found")
    return entry


def _create(db: Session, **fields) -> Entry:
    entry = Entry(user_id=get_settings().demo_user_id, status="pending", **fields)
    db.add(entry)
    db.commit()
    entry_id = entry.id
    ingest.process_entry(db, entry)
    db.expire_all()
    return _load(db, entry_id)


@router.post("", response_model=EntryOut, status_code=201)
def create_from_audio(
    db: DB,
    audio: Annotated[UploadFile, File()],
    recorded_at: Annotated[dt.datetime | None, Form()] = None,
):
    suffix = Path(audio.filename or "").suffix.lower()
    if suffix not in AUDIO_SUFFIXES:
        suffix = CONTENT_TYPES.get((audio.content_type or "").split(";")[0].strip().lower())
    if not suffix:
        raise HTTPException(415, "Unsupported audio format")
    data = audio.file.read(MAX_AUDIO_BYTES + 1)
    if not data:
        raise HTTPException(400, "The audio file is empty")
    if len(data) > MAX_AUDIO_BYTES:
        raise HTTPException(413, "The audio file is larger than 25 MB")

    folder = get_settings().upload_dir
    folder.mkdir(parents=True, exist_ok=True)
    filename = f"{uuid.uuid4().hex}{suffix}"  # never trust the client's filename
    (folder / filename).write_bytes(data)
    return _create(db, audio_path=filename, recorded_at=_recorded_at(recorded_at))


@router.post("/text", response_model=EntryOut, status_code=201)
def create_from_text(db: DB, body: TextEntryIn):
    return _create(db, transcript=body.text.replace("\x00", ""), recorded_at=_recorded_at(body.recorded_at))


@router.get("", response_model=list[EntryOut])
def list_entries(
    db: DB,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    return db.scalars(
        select(Entry)
        .where(Entry.user_id == get_settings().demo_user_id)
        .order_by(Entry.recorded_at.desc(), Entry.id.desc())
        .options(*LOADED)
        .limit(limit)
        .offset(offset)
    ).all()


@router.get("/{entry_id}", response_model=EntryOut)
def get_entry(db: DB, entry_id: int):
    return _load(db, entry_id)


@router.delete("/{entry_id}", status_code=204)
def delete_entry(db: DB, entry_id: int):
    entry = _load(db, entry_id)
    event_ids = [f.calendar_event_id for f in [*entry.promises, *entry.birthdays] if f.calendar_event_id]
    audio_path, transcript, user_id = entry.audio_path, entry.transcript or "", entry.user_id

    db.delete(entry)
    db.flush()
    delete_orphans(db, user_id, transcript)
    db.commit()

    # Outside the database, so best effort once the delete has committed.
    for event_id in event_ids:
        try:
            calendar.delete_event(event_id)
        except Exception:
            log.exception("could not delete calendar event %s", event_id)
    if audio_path:
        try:
            (get_settings().upload_dir / audio_path).unlink(missing_ok=True)
        except OSError:
            log.exception("could not delete audio %s", audio_path)
    return Response(status_code=204)

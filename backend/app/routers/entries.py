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
from app.models import Entry
from app.routers.stub import NOT_BUILT, not_built
from app.schemas import EntryOut, TextEntryIn
from app.services import deletion, ingest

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
    selectinload(Entry.mentions),
    selectinload(Entry.events),
    selectinload(Entry.places),
    selectinload(Entry.commitments),
    selectinload(Entry.wishes),
    selectinload(Entry.important_dates),
    selectinload(Entry.screenshot_items),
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
    entry = Entry(user_id=get_settings().demo_user_id, status="processing", **fields)
    db.add(entry)
    db.commit()
    entry_id = entry.id
    ingest.process_entry(db, entry)
    db.expire_all()
    return _load(db, entry_id)


@router.post("/voice", response_model=EntryOut, status_code=201)
def create_from_voice(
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
    return _create(db, kind="voice", audio_path=filename, recorded_at=_recorded_at(recorded_at))


@router.post("/text", response_model=EntryOut, status_code=201)
def create_from_text(db: DB, body: TextEntryIn):
    return _create(
        db, kind="text", raw_text=body.text.replace("\x00", ""), recorded_at=_recorded_at(body.recorded_at)
    )


@router.post("/screenshot", responses=NOT_BUILT)
def create_from_screenshot():
    raise not_built("P5")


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


@router.patch("/{entry_id}", responses=NOT_BUILT)
def edit_entry(entry_id: int):
    raise not_built("P3")


@router.delete("/{entry_id}", status_code=204)
def delete_entry(db: DB, entry_id: int):
    entry = _load(db, entry_id)
    files = [name for name in (entry.audio_path, entry.image_path) if name]
    deletion.delete_entry(db, entry)
    db.commit()

    for name in files:  # outside the database, so only once the delete has committed
        try:
            (get_settings().upload_dir / name).unlink(missing_ok=True)
        except OSError:
            log.exception("could not delete upload %s", name)
    return Response(status_code=204)


@router.get("/{entry_id}/review", responses=NOT_BUILT)
def get_review(entry_id: int):
    raise not_built("P2")


@router.post("/{entry_id}/commit", responses=NOT_BUILT)
def commit_entry(entry_id: int):
    raise not_built("P2")

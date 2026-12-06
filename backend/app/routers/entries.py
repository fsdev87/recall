import datetime as dt
import logging
import mimetypes
import uuid
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, Query, Response, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.config import get_settings
from app.deps import DB, UserId
from app.models import Entry
from app.schemas import CommitIn, EntryOut, EntryPatchIn, ReviewOut, TextEntryIn
from app.services import changes, deletion, identity_hint, ingest, review, revision, screenshots, storage, vision

router = APIRouter(prefix="/entries", tags=["entries"])
log = logging.getLogger("recall.entries")

MAX_AUDIO_BYTES = 25 * 1024 * 1024  # Groq free-tier limit
MAX_IMAGE_BYTES = 10 * 1024 * 1024  # sent to Gemini inline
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


def _load(db: Session, user_id: uuid.UUID, entry_id: int) -> Entry:
    query = select(Entry).where(Entry.id == entry_id, Entry.user_id == user_id)
    entry = db.scalar(query.options(*LOADED))
    if not entry:
        raise HTTPException(404, "Entry not found")
    return entry


def _create(db: Session, user_id: uuid.UUID, **fields) -> Entry:
    entry = Entry(user_id=user_id, status="processing", **fields)
    db.add(entry)
    db.commit()
    entry_id = entry.id
    if entry.kind == "screenshot":
        screenshots.process(db, entry)
    else:
        ingest.process_entry(db, entry)
    db.expire_all()
    return _load(db, user_id, entry_id)


@router.post("/voice", response_model=EntryOut, status_code=201)
def create_from_voice(
    db: DB,
    user_id: UserId,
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

    filename = f"{uuid.uuid4().hex}{suffix}"  # never trust the client's filename
    storage.put(db, filename, data, _media_type(filename))
    return _create(db, user_id, kind="voice", audio_path=filename, recorded_at=_recorded_at(recorded_at))


@router.post("/text", response_model=EntryOut, status_code=201)
def create_from_text(db: DB, user_id: UserId, body: TextEntryIn):
    return _create(
        db, user_id, kind="text", raw_text=body.text.replace("\x00", ""), recorded_at=_recorded_at(body.recorded_at)
    )


@router.post("/screenshot", response_model=EntryOut, status_code=201)
def create_from_screenshot(
    db: DB,
    user_id: UserId,
    image: Annotated[UploadFile, File()],
    recorded_at: Annotated[dt.datetime | None, Form()] = None,
):
    data = image.file.read(MAX_IMAGE_BYTES + 1)
    if not data:
        raise HTTPException(400, "The image file is empty")
    if len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(413, "The image is larger than 10 MB")
    if not (kind := vision.image_type(data)):
        raise HTTPException(415, "Upload a PNG, JPEG or WebP image")

    filename = f"{uuid.uuid4().hex}{kind[0]}"
    storage.put(db, filename, data, _media_type(filename))
    return _create(db, user_id, kind="screenshot", image_path=filename, recorded_at=_recorded_at(recorded_at))


@router.get("", response_model=list[EntryOut])
def list_entries(
    db: DB,
    user_id: UserId,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    return db.scalars(
        select(Entry)
        .where(Entry.user_id == user_id)
        .order_by(Entry.recorded_at.desc(), Entry.id.desc())
        .options(*LOADED)
        .limit(limit)
        .offset(offset)
    ).all()


@router.get("/{entry_id}", response_model=EntryOut)
def get_entry(db: DB, user_id: UserId, entry_id: int):
    return _load(db, user_id, entry_id)


@router.patch("/{entry_id}", response_model=EntryOut)
def edit_entry(db: DB, user_id: UserId, entry_id: int, body: EntryPatchIn):
    revision.edit_entry(db, user_id, entry_id, body.raw_text)
    db.expire_all()
    return _load(db, user_id, entry_id)


@router.delete("/{entry_id}", status_code=204)
def delete_entry(db: DB, user_id: UserId, entry_id: int):
    entry = _load(db, user_id, entry_id)
    files = [name for name in (entry.audio_path, entry.image_path) if name]
    deletion.delete_entry(db, entry)
    db.commit()

    storage.remove(db, files)  # only once the delete has committed
    return Response(status_code=204)


@router.get("/{entry_id}/audio")
def get_audio(db: DB, user_id: UserId, entry_id: int):
    return _file(db, _load(db, user_id, entry_id).audio_path)


@router.get("/{entry_id}/image")
def get_image(db: DB, user_id: UserId, entry_id: int):
    return _file(db, _load(db, user_id, entry_id).image_path)


@router.post("/{entry_id}/retry", response_model=EntryOut)
def retry_entry(db: DB, user_id: UserId, entry_id: int):
    """B4 (A4): run a failed entry through its pipeline again, e.g. after a model or network error."""
    entry = _load(db, user_id, entry_id)
    if entry.status != "failed":
        raise HTTPException(409, "Only a failed entry can be retried")
    if entry.kind == "voice" and not entry.raw_text:
        entry.raw_text = None  # transcribe again
    entry.status = "processing"
    db.commit()
    if entry.kind == "screenshot":
        screenshots.process(db, entry)
    else:
        ingest.process_entry(db, entry)
    db.expire_all()
    return _load(db, user_id, entry_id)


@router.get("/{entry_id}/review", response_model=ReviewOut)
def get_review(db: DB, user_id: UserId, entry_id: int):
    return review.build_review(db, _load(db, user_id, entry_id))


@router.post("/{entry_id}/mentions/{mention_id}/hint", response_model=identity_hint.HintOut)
def mention_hint(db: DB, user_id: UserId, entry_id: int, mention_id: int):
    """F3 (A4): a model hint for an ambiguous name, checked by code. Shown only; never linked (R5)."""
    return identity_hint.hint(db, user_id, entry_id, mention_id)


@router.post("/{entry_id}/commit", response_model=EntryOut)
def commit_entry(db: DB, user_id: UserId, entry_id: int, body: CommitIn | None = None):
    changes.after_commit(db, review.commit_entry(db, user_id, entry_id, body or CommitIn()))
    db.commit()
    db.expire_all()
    return _load(db, user_id, entry_id)


def _media_type(name: str) -> str:
    if name.endswith(".webm"):
        return "audio/webm"
    return mimetypes.guess_type(name)[0] or "application/octet-stream"


def _file(db, name: str | None) -> Response:
    if not name:
        raise HTTPException(404, "This entry has no file")
    try:
        data = storage.get(db, name)
    except storage.NotStored:
        raise HTTPException(404, "The file is no longer stored") from None
    return Response(data, media_type=_media_type(name), headers={"Cache-Control": "private, max-age=3600"})

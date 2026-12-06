"""Editing an entry's text (SPEC 6.7): keep a revision, extract again and show what changed before commit."""

import logging
import uuid

from rapidfuzz import fuzz
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.errors import Refused
from app.models import FACT_MODELS, Commitment, Entry, EntryRevision, Event, ImportantDate, Mention, Place, Wish
from app.services import audit, extract, facts, identity, ingest, romanise

log = logging.getLogger("recall.revision")
SAME_FACT = 60  # below this similarity an old and a new fact are different facts
SAME_WORDS = 85


def edit_entry(db: Session, user_id: uuid.UUID, entry_id: int, raw_text: str) -> Entry:
    """Commits. The model is called first, so a failure changes nothing."""
    entry = db.scalar(select(Entry).where(Entry.id == entry_id, Entry.user_id == user_id))
    if not entry:
        raise Refused(404, "Entry not found")
    if entry.kind == "screenshot":
        raise Refused(409, "Edit a screenshot's fields on its review screen instead")
    if entry.status == "processing":
        raise Refused(409, "This entry is still processing")
    raw_text = raw_text.replace("\x00", "")
    if entry.raw_text == raw_text and entry.status != "failed":
        return entry

    db.rollback()  # no connection is held during the model call
    try:
        raw_text = romanise.romanise(raw_text, entry_id)  # D96: an edit typed in Urdu script
        proposed = extract.extract(raw_text, entry_id)
    except Exception as error:
        log.exception("re-extraction of entry %s failed", entry_id)
        raise Refused(502, "Could not read the new text right now. The entry was not changed.") from error

    entry = db.scalar(select(Entry).where(Entry.id == entry_id, Entry.user_id == user_id).with_for_update())
    if not entry:
        raise Refused(404, "Entry not found")
    if entry.raw_text is not None:
        db.add(EntryRevision(entry_id=entry.id, raw_text=entry.raw_text))

    decided = _decisions(db, entry.id)
    # Proposals nobody confirmed are replaced. Confirmed facts stay current until the edit is committed.
    for model in (Event, *[m for m in FACT_MODELS.values() if m is not Event]):
        db.execute(delete(model).where(model.entry_id == entry.id, model.status == "pending"))
    db.execute(delete(Mention).where(Mention.entry_id == entry.id))
    db.flush()
    db.expire_all()

    existing = facts.of_entry(db, entry.id, "confirmed")
    entry.raw_text, entry.status = raw_text, "review"
    entry.prompt_version = extract.PROMPT_VERSION
    entry.embedding = None
    uses = ingest.store_candidates(db, entry, proposed, raw_text, entry.recorded_at, "entry_edit")
    difference = reconcile(db, entry, existing, uses)
    _restore_decisions(db, entry.id, decided)

    audit.record(db, user_id, "user", "entry.edited", "entry", entry.id)
    audit.record(db, user_id, "system", "entry.extracted", "entry", entry.id, after=proposed.model_dump(mode="json"))
    audit.record(db, user_id, "system", "entry.reextracted", "entry", entry.id, after=difference)
    db.commit()
    ingest.embed_entry(db, entry, raw_text, entry_id)
    return entry


def _decisions(db: Session, entry_id: int) -> dict[str, int]:
    """Names the user already resolved here, so an edit does not ask again."""
    found: dict[str, set[int]] = {}
    for mention in db.scalars(select(Mention).where(Mention.entry_id == entry_id, Mention.person_id.is_not(None))):
        found.setdefault(identity.normalise_alias(mention.surface_text), set()).add(mention.person_id)
    return {alias: next(iter(ids)) for alias, ids in found.items() if len(ids) == 1}


def _restore_decisions(db: Session, entry_id: int, decided: dict[str, int]) -> None:
    mentions = db.scalars(select(Mention).where(Mention.entry_id == entry_id)).all()
    aliases = [identity.normalise_alias(mention.surface_text) for mention in mentions]
    for mention, alias in zip(mentions, aliases, strict=True):
        if aliases.count(alias) == 1 and alias in decided:
            mention.resolution, mention.person_id = "user_confirmed", decided[alias]


def reconcile(db: Session, entry: Entry, existing: list, uses: list) -> dict:
    """Added, changed and removed facts. An unchanged fact keeps its confirmed row."""
    names: dict[tuple, set[str]] = {}
    for use in uses:
        names.setdefault(facts.key(use.fact), set()).add(identity.normalise_alias(use.surface))
    proposed = facts.of_entry(db, entry.id, "pending")
    # Compare with what extraction said last time, not with the user's corrections of it.
    baseline = {}
    for old in existing:
        versions = [v for v in facts.lineage(db, old) if v.change_reason in ("extraction", "entry_edit")]
        baseline[facts.key(old)] = versions[-1] if versions else old

    scored = []
    for old in existing:
        for new in proposed:
            if type(old) is type(new) and (score := _similarity(baseline[facts.key(old)], new)) >= SAME_FACT:
                scored.append((score, facts.key(old), facts.key(new)))
    pairs, matched = {}, set()
    for _, old_key, new_key in sorted(scored, key=lambda row: -row[0]):
        if old_key not in matched and new_key not in pairs:
            pairs[new_key] = old_key
            matched.add(old_key)

    by_key = {facts.key(fact): fact for fact in existing}
    added, changed, unchanged = [], [], []
    place_now = {}  # new place id -> the current place it is the same as
    for new in sorted(proposed, key=lambda fact: not isinstance(fact, Place)):
        key = facts.key(new)
        if not (old_key := pairs.get(key)):
            added.append(facts.key_out(new))
            continue
        old = by_key[old_key]
        if _same(db, baseline[old_key], new, names.get(key, set())):
            unchanged.append((key, new))
            if isinstance(new, Place):
                place_now[new.id] = old.id
        else:
            new.supersedes_id = old.id
            new.version = max(v.version for v in facts.lineage(db, old) if v.id != new.id) + 1
            changed.append(facts.key_out(new))

    for fact in proposed:
        if isinstance(fact, Event) and fact.place_id in place_now:
            fact.place_id = place_now[fact.place_id]
    db.flush()
    dropped = {key for key, _ in unchanged}
    for mention in db.scalars(select(Mention).where(Mention.entry_id == entry.id)):
        stored = dict(mention.candidates)
        stored["facts"] = [link for link in stored["facts"] if (link["type"], link["id"]) not in dropped]
        mention.candidates = stored
    for _, fact in sorted(unchanged, key=lambda row: not isinstance(row[1], Event)):
        db.expire(fact)
        db.delete(fact)
        db.flush()
    removed = [facts.key_out(old) for old in existing if facts.key(old) not in matched]
    return {"added": added, "changed": changed, "removed": removed}


def _words(fact) -> str:
    for name in ("description", "item", "name", "kind", "title"):
        if value := getattr(fact, name, None):
            return value
    return ""


def _similarity(old, new) -> float:
    if isinstance(old, ImportantDate):
        if old.kind != new.kind:
            return 0
        return 100 if old.source_span == new.source_span else SAME_FACT + fuzz.ratio(old.source_span, new.source_span) / 4
    return max(fuzz.ratio(old.source_span, new.source_span), fuzz.token_set_ratio(_words(old), _words(new)))


def _same(db: Session, old, new, named: set[str]) -> bool:
    if isinstance(old, Event):
        place = [fact.place.name.casefold() if fact.place else None for fact in (old, new)]
        fields = ("event_type", "modality", "event_date", "event_time")
        people = old.people
        if place[0] != place[1]:
            return False
    elif isinstance(old, Commitment):
        fields, people = ("direction", "due_date"), [old.counterpart] if old.counterpart else []
    elif isinstance(old, Place):
        fields, people = (), [old.recommended_by] if old.recommended_by else []
    elif isinstance(old, Wish):
        fields, people = (), [old.person] if old.person else []
    elif isinstance(old, ImportantDate):
        fields, people = ("kind", "month", "day", "year"), [old.person] if old.person else []
    else:
        return False
    if any(getattr(old, name) != getattr(new, name) for name in fields):
        return False

    known = [{identity.normalise_alias(p.display_name)} | {a.alias_normalised for a in p.aliases} for p in people]
    if len(named) != len(known) or not all(any(name in aliases for aliases in known) for name in named):
        return False
    # Extraction rewords descriptions, so wording alone counts only if the source words changed too.
    return old.source_span == new.source_span or fuzz.token_set_ratio(_words(old), _words(new)) >= SAME_WORDS

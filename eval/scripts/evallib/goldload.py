"""Each persona as its own user, with the gold facts as that user's reviewed memory.

The gold goes through the app's own store, review and commit code, as if extraction had been perfect and
the user had corrected what code got wrong. That isolates identity, Q&A and corrections from extraction
(SPEC 11: each component separately). What identity resolution decided before the simulated user answered
is recorded for the identity evaluation.
"""

import datetime as dt
import re
import uuid
from dataclasses import dataclass, field

from evallib import common

from sqlalchemy import select

from app.models import Commitment, Entry, Event, ImportantDate, PendingCorrection
from app.schemas import CommitIn, Extraction, MentionCandidates
from app.services import audit, changes, corrections, facts, identity, ingest, review
from scripts import personas as test_users

SECTIONS = {
    "event": "events",
    "place": "places",
    "commitment": "commitments",
    "wish": "wishes",
    "important_date": "important_dates",
}


@dataclass
class Persona:
    key: str
    user_id: uuid.UUID
    spec: dict
    people: dict[str, int] = field(default_factory=dict)  # person key -> id
    entries: dict[str, int] = field(default_factory=dict)  # dataset id -> id
    facts: dict[str, tuple[str, int]] = field(default_factory=dict)  # gold fact id -> (type, id)
    decisions: list[dict] = field(default_factory=list)  # for the identity evaluation
    user_fixes: int = 0

    @property
    def entry_key(self) -> dict[int, str]:
        return {value: key for key, value in self.entries.items()}


def user_name(key: str, purpose: str = "gold") -> str:
    return f"eval-{purpose}-{key}"


def _span(text: str, *needles) -> str:
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", text) if s]
    for needle in filter(None, needles):
        for sentence in sentences:
            if needle.casefold() in sentence.casefold():
                return sentence
    return text


def as_extraction(entry: dict) -> Extraction:
    """What a perfect extractor would return: phrases, never dates."""
    text, gold = entry["text"], entry["gold"]

    def verbatim(value):
        found = value and re.search(re.escape(value), text, re.IGNORECASE)
        return found[0] if found else value

    body = {
        "mentions": [
            {"surface_text": m["surface_text"], "relation_hint": m["relation_hint"], "source_span": verbatim(m["surface_text"])}
            for m in gold["mentions"]
        ],
        "events": [
            {
                "description": e["description"],
                "event_type": e["event_type"],
                "people": e["people_surfaces"],
                "place": e["place"],
                "date_phrase": e["date_phrase"],
                "time_phrase": e["time_phrase"],
                "modality": e["modality"],
                "source_span": _span(text, e["date_phrase"], *e["people_surfaces"]),
            }
            for e in gold["events"]
        ],
        "places": [
            {"name": p["name"], "recommended_by": p["recommended_by_surface"], "source_span": _span(text, p["name"])}
            for p in gold["places"]
        ],
        "commitments": [
            {
                "description": c["description"],
                "direction": c["direction"],
                "counterpart": c["counterpart_surface"],
                "date_phrase": c["date_phrase"],
                "source_span": _span(text, c["date_phrase"], c["counterpart_surface"]),
            }
            for c in gold["commitments"]
        ],
        "wishes": [
            {"person": w["person_surface"], "item": w["item"], "source_span": _span(text, w["person_surface"])}
            for w in gold["wishes"]
        ],
        "important_dates": [
            {
                "person": d["person_surface"],
                "kind": d["kind"],
                "date_phrase": d["date_phrase"],
                "source_span": _span(text, d["date_phrase"]),
            }
            for d in gold["important_dates"]
        ],
        "status_updates": [
            {"description": s["description"], "refers_to": s["refers_to"], "source_span": text}
            for s in gold["status_updates"]
        ],
    }
    return Extraction.model_validate(body, context={"raw_text": text})


def simulated_user(persona: Persona, resolved: list, gold_mentions: list[dict]) -> tuple[list, dict[int, str]]:
    """How a careful user answers the name cards. "Confirm all" where code is already right."""
    key_of: dict[int, str] = {}
    left = list(gold_mentions)
    for item in resolved:  # item: review.Resolved
        alias = identity.normalise_alias(item.mention.surface_text)
        options = [g for g in left if identity.normalise_alias(g["surface_text"]) == alias]
        options.sort(key=lambda g: g["surface_text"].casefold() != item.mention.surface_text.casefold())
        if options:
            key_of[item.mention.id] = options[0]["person_key"]
            left.remove(options[0])

    specs = {person["key"]: person for person in persona.spec["people"]}
    decisions = []
    for item in resolved:
        if not (key := key_of.get(item.mention.id)):
            if item.resolution == "unresolved":
                decisions.append({"mention_id": item.mention.id, "action": "ignore"})
            continue
        known, label = persona.people.get(key), specs[key]["disambiguator"]
        if known:
            if item.person_id != known:
                decisions.append({"mention_id": item.mention.id, "action": "link", "person_id": known})
        elif item.resolution != "new_person" or label:
            answer = {"mention_id": item.mention.id, "action": "new"}
            if label or item.candidates.people:
                answer["disambiguator"] = label or specs[key]["relation"] or key
            decisions.append(answer)
    return decisions, key_of


def load_memory(db, only: list[str] | None = None, embed: bool = True) -> dict[str, Persona]:
    by_persona: dict[str, list[dict]] = {}
    for entry in common.load("extraction"):
        by_persona.setdefault(entry["persona"], []).append(entry)

    loaded = {}
    for key, spec in common.personas().items():
        if only and key not in only:
            continue
        anchors = [{**a, "date": dt.date.fromisoformat(a["date"]) if a["date"] else None} for a in spec["anchors"]]
        user_id = test_users.create(db, user_name(key), anchors)  # resets that persona's data
        persona = Persona(key, user_id, spec)
        for entry in by_persona[key]:
            _remember(db, persona, entry, embed)
        loaded[key] = persona
        common.say(f"gold memory {key}: {len(persona.entries)} entries, {persona.user_fixes} review fixes")
    return loaded


def _remember(db, persona: Persona, entry: dict, embed: bool) -> None:
    text, gold = entry["text"], entry["gold"]
    recorded = dt.datetime.fromisoformat(entry["recorded_at"]).astimezone(dt.timezone.utc)
    row = Entry(user_id=persona.user_id, kind="text", raw_text=text, recorded_at=recorded, status="processing")
    db.add(row)
    db.flush()
    proposed = as_extraction(entry)
    ingest.store_candidates(db, row, proposed, text, recorded)
    audit.record(db, persona.user_id, "system", "entry.extracted", "entry", row.id, after=proposed.model_dump(mode="json"))
    row.status = "review"
    db.flush()
    persona.entries[entry["id"]] = row.id

    resolved = review.resolve_mentions(db, row)
    pending = facts.of_entry(db, row.id, "pending")
    stored = {name: [f for f in pending if facts.TYPE_OF[type(f)] == name] for name in SECTIONS}

    edits = []
    for name, section in SECTIONS.items():
        # Ids follow the proposal's order. Places that only host an event come after the recommended ones.
        for want, fact in zip(gold[section], stored[name], strict=False):
            persona.facts[want["id"]] = (name, fact.id)
            fixes = {}
            if isinstance(fact, Event):
                day = dt.date.fromisoformat(want["date"]) if want["date"] else None
                at = dt.time.fromisoformat(want["time"]) if want["time"] else None
                for column, value in (("event_date", day), ("event_time", at), ("modality", want["modality"])):
                    if getattr(fact, column) != value:
                        fixes[column] = value.isoformat() if hasattr(value, "isoformat") else value
            elif isinstance(fact, Commitment):
                day = dt.date.fromisoformat(want["due_date"]) if want["due_date"] else None
                if fact.due_date != day:
                    fixes["due_date"] = day.isoformat() if day else None
            elif isinstance(fact, ImportantDate):
                if (fact.month, fact.day) != (want["month"], want["day"]):
                    fixes = {"month": want["month"], "day": want["day"]}
            if fixes:
                persona.user_fixes += 1
                edits.append({"type": name, "id": fact.id, "changes": fixes})

    decisions, key_of = simulated_user(persona, resolved, gold["mentions"])
    known_before = dict(persona.people)
    for item in resolved:
        if key := key_of.get(item.mention.id):
            persona.decisions.append(
                {
                    "entry": entry["id"],
                    "persona": persona.key,
                    "surface": item.mention.surface_text,
                    "relation_hint": MentionCandidates.model_validate(item.mention.candidates).relation_hint,
                    "gold": key,
                    "known": key in known_before,
                    "resolution": item.resolution,
                    "chosen": next((k for k, v in known_before.items() if v == item.person_id), None),
                    "candidates": [
                        k for c in item.candidates.people for k, v in known_before.items() if v == c.person_id
                    ],
                }
            )

    body = CommitIn.model_validate({"edits": edits, "mention_decisions": decisions})
    done = review.commit_entry(db, persona.user_id, row.id, body)
    changes.after_commit(db, done)
    for item in resolved:
        if (key := key_of.get(item.mention.id)) and item.mention.person_id:
            persona.people.setdefault(key, item.mention.person_id)

    for update in gold["status_updates"]:
        fact_type, fact_id = persona.facts[update["target"]]
        target = facts.latest(db, facts.get_owned(db, persona.user_id, fact_type, fact_id))
        field_name = "state" if fact_type == "commitment" else "modality"
        change = {field_name: update["new_state"]}
        if update["new_state"] == "done":
            change["completed_by_entry_id"] = row.id
        changes.apply_edit(db, target, change, "correction")
        # The simulated user has dealt with whatever was proposed for this update.
        waiting = db.scalars(
            select(PendingCorrection).where(
                PendingCorrection.user_id == persona.user_id, PendingCorrection.status == "proposed"
            )
        ).all()
        for proposal in waiting:
            corrections.dismiss(db, persona.user_id, proposal.id)

    db.commit()
    if embed:
        ingest.embed_entry(db, row, text, row.id)
    db.expire_all()


def remove_all(db, purposes=("gold", "e2e")) -> None:
    db.rollback()
    for key in common.personas():
        for purpose in purposes:
            test_users.remove(db, user_name(key, purpose))

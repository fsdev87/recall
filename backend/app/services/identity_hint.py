"""F3 (A4): an optional model hint for an ambiguous name. The user still decides (R5).

The rule-based resolver (identity.py) never links an ambiguous name. When the user asks, the model sees
the entry and a few earlier lines about each candidate and may point at one, with a clue copied word for
word. Code checks that the person is one of the candidates and that the clue really appears in what the
model was shown; otherwise the hint is "no clear clue". Nothing is saved and nothing is linked.
"""

import uuid
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import Refused
from app.models import Entry, Mention, Person
from app.services import history, llm, review

PROMPT_VERSION = "hint_v1"
LINES_PER_PERSON = 5


class Hint(BaseModel):
    person_id: int | None = Field(description="One candidate's person_id, or null for none")
    evidence: str = Field(description="Copied word for word from the entry or that candidate's lines")
    reason: str


class HintOut(BaseModel):
    mention_id: int
    person_id: int | None
    display_name: str | None
    evidence: str | None
    reason: str
    status: Literal["suggested", "no_clue"]


def _normal(text: str) -> str:
    return " ".join(text.casefold().split())


def hint(db: Session, user_id: uuid.UUID, entry_id: int, mention_id: int) -> HintOut:
    mention = db.scalar(
        select(Mention).where(Mention.id == mention_id, Mention.entry_id == entry_id, Mention.user_id == user_id)
    )
    entry = db.get(Entry, entry_id)
    if mention is None or entry is None or entry.user_id != user_id:
        raise Refused(404, "No such name in this entry")
    # Candidates as the review screen shows them now: another entry may have added a person since.
    resolved = next((r for r in review.resolve_mentions(db, entry) if r.mention.id == mention.id), None)
    candidates = resolved.candidates.people if resolved else []
    if not candidates or resolved.resolution != "unresolved":
        raise Refused(409, "A hint is only for a name Recall could not decide")

    shown: dict[int, list[str]] = {}
    blocks = []
    for candidate in candidates:
        person = db.get(Person, candidate.person_id)
        if person is None or person.user_id != user_id:
            continue
        lines = [m["source_span"] for m in history.mentions(db, user_id, person.id) if m["entry_id"] != entry_id]
        shown[person.id] = lines[:LINES_PER_PERSON]
        label = f" ({person.disambiguator})" if person.disambiguator else ""
        relation = f", {person.relation}" if person.relation else ""
        quoted = "\n".join(f"  - {line}" for line in shown[person.id]) or "  - (no earlier lines)"
        blocks.append(f"person_id {person.id}: {person.display_name}{label}{relation}\n{quoted}")
    prompt = (
        f"New entry:\n{entry.raw_text}\n\nName as written: {mention.surface_text}\n"
        f"Where it appears: {mention.source_span}\n\nCandidates:\n" + "\n\n".join(blocks)
    )
    written = llm.structured("identity_hint", PROMPT_VERSION, prompt, Hint, entry_id=entry_id)

    none = HintOut(mention_id=mention.id, person_id=None, display_name=None, evidence=None,
                   reason="No clear clue in this entry. Choose the person yourself.", status="no_clue")
    if written.person_id is None or written.person_id not in shown:
        return none
    evidence = _normal(written.evidence)
    seen = [_normal(entry.raw_text or ""), *(_normal(line) for line in shown[written.person_id])]
    if len(evidence) < 3 or not any(evidence in text for text in seen):
        return none  # a clue the model did not copy from what it was shown is not a clue
    person = db.get(Person, written.person_id)
    label = f" ({person.disambiguator})" if person.disambiguator else ""
    return HintOut(mention_id=mention.id, person_id=person.id, display_name=f"{person.display_name}{label}",
                   evidence=written.evidence.strip(), reason=written.reason.strip(), status="suggested")

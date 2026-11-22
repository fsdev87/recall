import datetime as dt
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationInfo, model_validator

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]

EventType = Literal["meeting", "occasion", "other"]
Modality = Literal["happened", "planned", "tentative", "cancelled"]
Direction = Literal["i_owe", "owed_to_me"]
CommitmentState = Literal["open", "done", "cancelled"]
DateKind = Literal["birthday", "anniversary", "other"]
FactStatus = Literal["pending", "confirmed", "rejected", "superseded"]
ChangeReason = Literal["extraction", "user_edit", "correction", "entry_edit"]


# ---------- SPEC 6.2: what the LLM may propose. Phrases only, never dates. ----------


class Proposed(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_span: str = Field(min_length=1, description="Exact substring of the original text")

    def quoted(self) -> dict[str, str | None]:
        """Fields that must be copied from the text."""
        return {}

    @model_validator(mode="after")
    def grounded_in_text(self, info: ValidationInfo):
        raw_text = (info.context or {}).get("raw_text")
        if raw_text is None:
            raise ValueError("validation needs raw_text as context")
        if not self.source_span.strip() or self.source_span not in raw_text:
            raise ValueError(f"source_span {self.source_span!r} is not an exact substring of the text")
        # A date or name that is not in the text is one the model made up or worked out.
        for field, value in self.quoted().items():
            if value and value.casefold() not in raw_text.casefold():
                raise ValueError(f"{field} {value!r} must be copied verbatim from the text")
        return self


class MentionProposal(Proposed):
    surface_text: Text
    relation_hint: str | None = None

    def quoted(self):
        return {"surface_text": self.surface_text}


class EventProposal(Proposed):
    description: Text
    event_type: EventType
    people: list[Text]
    place: str | None = None
    date_phrase: str | None = None
    time_phrase: str | None = None
    modality: Modality

    def quoted(self):
        names = {f"people[{i}]": name for i, name in enumerate(self.people)}
        return {"date_phrase": self.date_phrase, "time_phrase": self.time_phrase, **names}


class PlaceProposal(Proposed):
    name: Text
    place_type: str | None = None
    recommended_by: str | None = None
    note: str | None = None

    def quoted(self):
        return {"recommended_by": self.recommended_by}


class CommitmentProposal(Proposed):
    description: Text
    direction: Direction
    counterpart: str | None = None
    date_phrase: str | None = None

    def quoted(self):
        return {"counterpart": self.counterpart, "date_phrase": self.date_phrase}


class WishProposal(Proposed):
    person: Text
    item: Text

    def quoted(self):
        return {"person": self.person}


class ImportantDateProposal(Proposed):
    person: Text
    kind: DateKind
    date_phrase: Text

    def quoted(self):
        return {"person": self.person, "date_phrase": self.date_phrase}


class StatusUpdateProposal(Proposed):
    description: Text
    refers_to: Literal["commitment", "event"] | None = None


class Extraction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mentions: list[MentionProposal]
    events: list[EventProposal]
    places: list[PlaceProposal]
    commitments: list[CommitmentProposal]
    wishes: list[WishProposal]
    important_dates: list[ImportantDateProposal]
    status_updates: list[StatusUpdateProposal]


# ---------- API responses ----------


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class PersonRef(ORMModel):
    id: int
    display_name: str
    disambiguator: str | None


class FactOut(ORMModel):
    id: int
    entry_id: int
    source_span: str
    status: FactStatus
    version: int
    supersedes_id: int | None
    change_reason: ChangeReason | None
    created_at: dt.datetime
    confirmed_at: dt.datetime | None


class PlaceOut(FactOut):
    name: str
    place_type: str | None
    note: str | None
    recommended_by: PersonRef | None


class EventOut(FactOut):
    description: str
    event_type: EventType
    event_date: dt.date | None
    event_time: dt.time | None
    date_phrase: str | None
    date_resolved: bool
    modality: Modality
    place: PlaceOut | None
    people: list[PersonRef]


class CommitmentOut(FactOut):
    description: str
    direction: Direction
    counterpart: PersonRef | None
    due_date: dt.date | None
    date_phrase: str | None
    date_resolved: bool
    state: CommitmentState
    completed_at: dt.datetime | None
    completed_by_entry_id: int | None


class WishOut(FactOut):
    person: PersonRef | None
    item: str
    note: str | None


class ImportantDateOut(FactOut):
    person: PersonRef | None
    kind: DateKind
    month: int | None
    day: int | None
    year: int | None


class ScreenshotItemOut(FactOut):
    category: Literal["event_poster", "invitation", "ticket", "recipe", "note", "other"]
    title: str | None
    event_date: dt.date | None
    event_time: dt.time | None
    venue: str | None
    fields: dict


class Candidate(BaseModel):
    person_id: int
    display_name: str
    disambiguator: str | None
    relation: str | None
    match: Literal["exact", "fuzzy"]
    score: float


class FactLink(BaseModel):
    type: Literal["event", "place", "commitment", "wish", "important_date"]
    id: int
    role: Literal["person", "recommended_by", "counterpart"]


class MentionCandidates(BaseModel):
    """Shape of mentions.candidates."""

    people: list[Candidate] = []
    # The facts that use this name, so commit can link them once the person is decided.
    facts: list[FactLink] = []


class MentionOut(ORMModel):
    id: int
    entry_id: int
    surface_text: str
    source_span: str
    person_id: int | None
    resolution: Literal["auto", "user_confirmed", "new_person", "unresolved"]
    candidates: MentionCandidates
    score: float | None


class EntryOut(ORMModel):
    id: int
    kind: Literal["voice", "text", "screenshot"]
    recorded_at: dt.datetime
    created_at: dt.datetime
    updated_at: dt.datetime
    audio_path: str | None
    image_path: str | None
    raw_text: str | None
    status: Literal["processing", "review", "committed", "failed"]
    prompt_version: str | None
    model: str | None
    mentions: list[MentionOut]
    events: list[EventOut]
    places: list[PlaceOut]
    commitments: list[CommitmentOut]
    wishes: list[WishOut]
    important_dates: list[ImportantDateOut]
    screenshot_items: list[ScreenshotItemOut]


class LastSeen(BaseModel):
    date: dt.date
    entry_id: int
    date_is_recording_day: bool


class PersonOut(PersonRef):
    relation: str | None
    notes: str | None
    aliases: list[str]


class PersonDetail(PersonOut):
    last_seen: LastSeen | None
    meetings_last_30_days: list[EventOut]
    important_dates: list[ImportantDateOut]
    wishes: list[WishOut]
    open_commitments: list[CommitmentOut]
    recommended_places: list[PlaceOut]
    recent_interactions: list[EventOut]


class Citation(BaseModel):
    entry_id: int
    recorded_at: dt.datetime
    snippet: str


class CorrectionOut(ORMModel):
    id: int
    input_text: str
    fact_type: str
    fact_id: int
    field: str
    old_value: object | None
    new_value: object | None
    status: Literal["proposed", "applied", "dismissed"]
    created_at: dt.datetime


class AskOut(BaseModel):
    intent: Literal["question", "correction", "status_update"]
    answer: str
    answer_type: Literal["full", "partial", "unknown", "conflict", "clarify", "correction_proposed"]
    citations: list[Citation]
    tools_used: list[str]
    route: Literal["sql", "rag", "both"]
    latency_ms: int
    correction: CorrectionOut | None = None
    options: list[PersonRef] = []  # the choices, when answer_type is "clarify"


# ---------- API requests ----------


class TextEntryIn(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20_000)]
    recorded_at: dt.datetime | None = None


class AskIn(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
    mode: Literal["agent", "sql_only", "rag_only"] = "agent"

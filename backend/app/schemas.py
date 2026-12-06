import datetime as dt
from typing import Annotated, ClassVar, Literal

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
    category: Literal[
        "event_poster", "invitation", "ticket", "appointment", "recipe", "note", "receipt", "contact", "other"
    ]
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
    # Two same-name people in one entry and code cannot tell whose fact this is: the user says (R5).
    shared: bool = False


class MentionCandidates(BaseModel):
    """Shape of mentions.candidates."""

    people: list[Candidate] = []
    # The facts that use this name, so commit can link them once the person is decided.
    facts: list[FactLink] = []
    relation_hint: str | None = None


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
    mentions: list["PersonMention"]
    overview: "PersonOverview | None" = None


class MonthCount(BaseModel):
    month: str
    count: int


class NamedCount(BaseModel):
    name: str
    count: int


class PersonCount(BaseModel):
    id: int
    display_name: str
    disambiguator: str | None
    count: int


class NextDate(BaseModel):
    date: dt.date
    kind: str
    days_until: int
    entry_id: int


class PersonOverview(BaseModel):
    """F8 (A4): counted by code from current facts."""

    first_seen: dt.date | None
    times_met: int
    entries_mentioning: int
    meetings_by_month: list[MonthCount]
    places_together: list[NamedCount]
    seen_with: list[PersonCount]
    upcoming_plans: list[EventOut]
    kept_commitments: list[CommitmentOut]
    next_important_date: NextDate | None


class PersonMention(BaseModel):
    id: int
    entry_id: int
    surface_text: str
    source_span: str
    recorded_at: dt.datetime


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
    model_config = ConfigDict(from_attributes=True)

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


# ---------- Review (SPEC 6.5) and edits ----------

FactType = Literal["event", "place", "commitment", "wish", "important_date", "screenshot_item"]
Category = Literal[
    "event_poster", "invitation", "ticket", "appointment", "recipe", "note", "receipt", "contact", "other"
]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class EditModel(BaseModel):
    """What may be changed on one fact type. An omitted field is left alone, null clears it."""

    model_config = ConfigDict(extra="forbid")
    required: ClassVar[tuple[str, ...]] = ()

    @model_validator(mode="after")
    def keep_required(self):
        for field in self.required:
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be empty")
        return self


class EventEdit(EditModel):
    required = ("description", "event_type", "modality", "person_ids")
    description: Text | None = None
    event_type: EventType | None = None
    event_date: dt.date | None = None
    event_time: dt.time | None = None
    modality: Modality | None = None
    place_id: int | None = None
    person_ids: list[int] | None = None

    @model_validator(mode="after")
    def wall_clock(self):
        if self.event_time and self.event_time.tzinfo:
            raise ValueError("event_time is the user's wall-clock time, without an offset")
        return self


class PlaceEdit(EditModel):
    required = ("name",)
    name: Text | None = None
    place_type: str | None = None
    note: str | None = None
    recommended_by_person_id: int | None = None


class CommitmentEdit(EditModel):
    required = ("description", "direction", "state")
    description: Text | None = None
    direction: Direction | None = None
    due_date: dt.date | None = None
    state: CommitmentState | None = None
    counterpart_person_id: int | None = None


class WishEdit(EditModel):
    required = ("item", "person_id")
    item: Text | None = None
    note: str | None = None
    person_id: int | None = None


class ImportantDateEdit(EditModel):
    required = ("kind", "month", "day", "person_id")
    kind: DateKind | None = None
    month: Annotated[int, Field(ge=1, le=12)] | None = None
    day: Annotated[int, Field(ge=1, le=31)] | None = None
    year: Annotated[int, Field(ge=1900, le=2100)] | None = None
    person_id: int | None = None


class ScreenshotItemEdit(EditModel):
    required = ("category",)
    category: Category | None = None
    title: str | None = None
    event_date: dt.date | None = None
    event_time: dt.time | None = None
    venue: str | None = None

    @model_validator(mode="after")
    def wall_clock(self):
        if self.event_time and self.event_time.tzinfo:
            raise ValueError("event_time is the user's wall-clock time, without an offset")
        return self


EDIT_MODELS: dict[str, type[EditModel]] = {
    "event": EventEdit,
    "place": PlaceEdit,
    "commitment": CommitmentEdit,
    "wish": WishEdit,
    "important_date": ImportantDateEdit,
    "screenshot_item": ScreenshotItemEdit,
}


class FactKey(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: FactType
    id: int


class FactEditIn(FactKey):
    changes: dict


class LinkDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mention_id: int
    action: Literal["link"]
    person_id: int
    facts: list[FactKey] = []  # which shared facts are about this person


class NewDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mention_id: int
    action: Literal["new"]
    display_name: Name | None = None  # defaults to the name as spoken
    disambiguator: Name | None = None
    relation: Name | None = None
    facts: list[FactKey] = []


class IgnoreDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mention_id: int
    action: Literal["ignore"]  # not a person to remember


MentionDecision = Annotated[LinkDecision | NewDecision | IgnoreDecision, Field(discriminator="action")]


class CommitIn(BaseModel):
    """An empty body is "confirm all"."""

    model_config = ConfigDict(extra="forbid")

    edits: list[FactEditIn] = []
    rejected: list[FactKey] = []
    mention_decisions: list[MentionDecision] = []
    keep: list[FactKey] = []  # after an entry edit: removed facts to keep anyway


class EntryPatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    raw_text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20_000)]


class ReviewCandidate(Candidate):
    last_seen: dt.date | None = None
    snippet: str | None = None


class ReviewCandidates(MentionCandidates):
    people: list[ReviewCandidate] = []


class ReviewMention(MentionOut):
    candidates: ReviewCandidates


class DateResolution(FactKey):
    phrase: str | None
    date: dt.date | None
    resolved: bool


class ReviewDiff(BaseModel):
    added: list[FactKey]
    changed: list[FactKey]  # the pending new version, its supersedes_id is the old one
    removed: list[FactKey]  # confirmed facts that commit will retire unless kept


class ReviewOut(BaseModel):
    entry: EntryOut
    audio_url: str | None
    image_url: str | None
    mentions: list[ReviewMention]
    date_resolutions: list[DateResolution]
    will_suggest: list[FactKey]
    diff: ReviewDiff | None


class AnchorOut(ORMModel):
    id: int
    name: str
    aliases: list[str]
    date: dt.date | None


class AnchorIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: dt.date | None


# ---------- People, conflicts, suggestions, dashboard ----------


class PersonEditIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: Name | None = None
    disambiguator: Name | None = None
    relation: Name | None = None
    notes: Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000)] | None = None
    add_aliases: list[Name] | None = None


class MergeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    other_id: int


class SplitIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mention_ids: Annotated[list[int], Field(min_length=1)]
    display_name: Name
    disambiguator: Name | None = None


FACT_OUT: dict[str, type[FactOut]] = {
    "event": EventOut,
    "place": PlaceOut,
    "commitment": CommitmentOut,
    "wish": WishOut,
    "important_date": ImportantDateOut,
    "screenshot_item": ScreenshotItemOut,
}
_TABLE_TYPE = {
    "events": "event",
    "places": "place",
    "commitments": "commitment",
    "wishes": "wish",
    "important_dates": "important_date",
    "screenshot_items": "screenshot_item",
}


def fact_out(fact) -> dict:
    return FACT_OUT[_TABLE_TYPE[fact.__tablename__]].model_validate(fact).model_dump(mode="json")


class ConflictOut(BaseModel):
    id: int
    fact_type: FactType
    fact_a: dict
    fact_b: dict
    field: str
    status: Literal["open", "resolved"]
    resolution: Literal["a", "b", "both_valid", "edited"] | None
    created_at: dt.datetime
    resolved_at: dt.datetime | None


class ResolveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resolution: Literal["a", "b", "both_valid", "edited"]
    edit: FactEditIn | None = None


class SuggestionOut(ORMModel):
    id: int
    entry_id: int | None
    source_fact_type: FactType
    source_fact_id: int
    action: Literal["create", "update", "delete"]
    title: str
    start_date: dt.date
    start_time: dt.time | None
    all_day: bool
    recurrence: str | None
    status: Literal["suggested", "approved", "dismissed", "created", "failed", "stale"]
    calendar_event_id: str | None
    created_at: dt.datetime
    decided_at: dt.datetime | None


class DashboardOut(BaseModel):
    i_owe: list[CommitmentOut]
    owed_to_me: list[CommitmentOut]
    upcoming_events: list[EventOut]
    overdue: list[CommitmentOut]
    completed: list[CommitmentOut]


class InboxOut(BaseModel):
    entries: list[EntryOut]
    conflicts: list[ConflictOut]
    corrections: list[CorrectionOut]
    suggestions: list[SuggestionOut]


PersonDetail.model_rebuild()

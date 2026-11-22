import datetime as dt
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationInfo, model_validator

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]

# ---------- What the LLM may propose. Note: date PHRASES only, never dates. ----------


class Proposed(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_span: str = Field(min_length=1, description="Exact substring of the transcript")

    @model_validator(mode="after")
    def grounded_in_transcript(self, info: ValidationInfo):
        transcript = (info.context or {}).get("transcript")
        if transcript is None:
            raise ValueError("validation needs the transcript as context")
        if not self.source_span.strip() or self.source_span not in transcript:
            raise ValueError(f"source_span {self.source_span!r} is not an exact substring of the transcript")
        # A phrase that is not in the transcript is a date the model worked out by itself.
        phrase = getattr(self, "date_phrase", None)
        if phrase and phrase.casefold() not in transcript.casefold():
            raise ValueError(f"date_phrase {phrase!r} must be copied verbatim from the transcript")
        return self


class PersonMention(Proposed):
    name: Text
    relation: str | None = None


class EventProposal(Proposed):
    description: Text
    people: list[Text]
    place: str | None = None
    date_phrase: str | None = None


class PlaceProposal(Proposed):
    name: Text
    recommended_by: str | None = None
    note: str | None = None


class PromiseProposal(Proposed):
    description: Text
    to_person: str | None = None
    date_phrase: str | None = None


class WishProposal(Proposed):
    person: Text
    item: Text


class BirthdayProposal(Proposed):
    person: Text
    date_phrase: Text


class Extraction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    people_mentioned: list[PersonMention]
    events: list[EventProposal]
    places: list[PlaceProposal]
    promises: list[PromiseProposal]
    wishes: list[WishProposal]
    birthdays: list[BirthdayProposal]


# ---------- API ----------


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class PersonRef(ORMModel):
    id: int
    canonical_name: str


class FactOut(ORMModel):
    id: int
    entry_id: int
    source_span: str
    created_at: dt.datetime


class PlaceOut(FactOut):
    name: str
    note: str | None
    recommended_by: PersonRef | None


class EventOut(FactOut):
    description: str
    event_date: dt.date | None
    date_phrase: str | None
    place: PlaceOut | None
    people: list[PersonRef]


class PromiseOut(FactOut):
    description: str
    to_person: PersonRef | None
    due_date: dt.date | None
    date_phrase: str | None
    status: Literal["open", "done"]
    calendar_event_id: str | None


class WishOut(FactOut):
    person: PersonRef
    item: str


class BirthdayOut(FactOut):
    person: PersonRef
    month: int
    day: int
    calendar_event_id: str | None


class EntryOut(ORMModel):
    id: int
    recorded_at: dt.datetime
    created_at: dt.datetime
    audio_path: str | None
    transcript: str | None
    status: Literal["pending", "done", "needs_review", "failed"]
    prompt_version: str | None
    model: str | None
    events: list[EventOut]
    places: list[PlaceOut]
    promises: list[PromiseOut]
    wishes: list[WishOut]
    birthdays: list[BirthdayOut]


class TextEntryIn(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20_000)]
    recorded_at: dt.datetime | None = None


class AskIn(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class Citation(BaseModel):
    entry_id: int
    recorded_at: dt.datetime
    excerpt: str


class AskOut(BaseModel):
    answer: str
    citations: list[Citation]
    tools_used: list[str]


class PersonOut(PersonRef):
    aliases: list[str]


class PersonDetail(PersonOut):
    last_seen: dt.date | None
    birthday: BirthdayOut | None
    events: list[EventOut]
    promises: list[PromiseOut]
    wishes: list[WishOut]
    recommended_places: list[PlaceOut]

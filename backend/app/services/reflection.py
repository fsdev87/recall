"""F7 weekly reflection (D90).

Code chooses every fact, date and count; the model only words them. Each sentence must cite the
facts it uses, may not add numbers or dates that are not in those facts, and may not say anything
about feelings, health, personality or how close people are unless that exact word is in a cited
fact. A section that fails these checks is written by the template instead, and so is any fact the
model left out. The reflection keeps "what you recorded" apart from "what your entries add up to"
(counts made by code), as the instructor asked.
"""

import datetime as dt
import logging
import re
import uuid
from dataclasses import dataclass, field

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Commitment, Entry, Event, ImportantDate, Mention, Person, Place, Reflection, Wish
from app.services import dates, facts, llm

log = logging.getLogger("recall.reflection")
PROMPT_VERSION = "reflect_v1"
SECTIONS = {
    "met": "Who you saw",
    "promises_made": "Promises you recorded",
    "promises_done": "Promises completed",
    "due": "Open promises: overdue or due soon",
    "coming_up": "Coming up next week",
    "dates": "Birthdays and dates in the next two weeks",
    "wishes": "Wishes you noted",
    "places": "Places you noted",
}
# Words about inner states, health, personality or relationship quality (SPEC 10, "No inferences").
INFERENCE_WORDS = re.compile(
    r"\b(happy|happier|happiest|sad|sadly|upset|angry|anger|lonely|loneliness|stress(ed|ful)?|anxious|anxiety|"
    r"depress\w*|worried|worry|mood|emotion\w*|feel(s|ing|ings)?|felt|love[sd]?|hate[sd]?|close(r|st)? (friend|bond)|"
    r"bond(ed|ing)?|relationship|friendship (is|was)|drift\w*|neglect\w*|healthy|unhealthy|sick|ill(ness)?|"
    r"tired|exhaust\w*|introvert\w*|extrovert\w*|personality|seem(s|ed)?|probably|likely|must have|clearly enjoys?)\b",
    re.IGNORECASE,
)
NUMBER = re.compile(r"\d+")


@dataclass
class Item:
    ref: str
    section: str
    fact_type: str
    fact_id: int
    entry_id: int
    data: dict
    template: str

    def text(self) -> str:
        return " ".join(str(value) for value in self.data.values() if value is not None)


@dataclass
class WeekData:
    week_start: dt.date
    week_end: dt.date
    items: list[Item] = field(default_factory=list)
    stats: dict = field(default_factory=dict)


class Sentence(BaseModel):
    text: str = Field(max_length=400)
    refs: list[str]


class SectionText(BaseModel):
    key: str
    sentences: list[Sentence]


class Written(BaseModel):
    sections: list[SectionText]


def week_of(day: dt.date) -> dt.date:
    """The Monday of the week containing `day`."""
    return day - dt.timedelta(days=day.weekday())


def last_full_week() -> dt.date:
    return week_of(dates.today()) - dt.timedelta(days=7)


def _day(value: dt.date | None) -> str | None:
    return f"{value.strftime('%a')} {value.day} {value.strftime('%b')}" if value else None


def _names(people: list[Person]) -> str:
    names = [p.display_name for p in people]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1] if names else ""


def _local_range(start: dt.date, end: dt.date) -> tuple[dt.datetime, dt.datetime]:
    tz = get_settings().tz
    return (
        dt.datetime.combine(start, dt.time.min, tzinfo=tz),
        dt.datetime.combine(end + dt.timedelta(days=1), dt.time.min, tzinfo=tz),
    )


def collect(db: Session, user_id: uuid.UUID, week_start: dt.date) -> WeekData:
    """Every confirmed, current fact the reflection may mention. Pure SQL and code, no model."""
    week_end = week_start + dt.timedelta(days=6)
    data = WeekData(week_start, week_end)
    since, until = _local_range(week_start, week_end)
    recorded_this_week = select(Entry.id).where(
        Entry.user_id == user_id, Entry.recorded_at >= since, Entry.recorded_at < until
    )
    counter = iter(range(1, 10_000))

    def add(section, fact_type, fact, values, template):
        data.items.append(Item(f"F{next(counter)}", section, fact_type, fact.id, fact.entry_id, values, template))

    met = db.scalars(
        select(Event)
        .where(Event.user_id == user_id, facts.current(Event), Event.modality == "happened",
               Event.event_date >= week_start, Event.event_date <= week_end)
        .order_by(Event.event_date, Event.id)
    ).all()
    for event in met:
        values = {"what": event.description, "with": _names(event.people) or None, "on": _day(event.event_date),
                  "at": event.place.name if event.place else None}
        who = f" with {values['with']}" if values["with"] else ""
        where = f" at {values['at']}" if values["at"] else ""
        add("met", "event", event, values, f"On {values['on']}: {event.description}{who}{where}.")

    made = db.scalars(
        select(Commitment)
        .where(Commitment.user_id == user_id, facts.current(Commitment), Commitment.entry_id.in_(recorded_this_week))
        .order_by(Commitment.id)
    ).all()
    for c in made:
        person = c.counterpart.display_name if c.counterpart else None
        values = {"promise": c.description, "who": person, "direction": "you owe" if c.direction == "i_owe" else "owed to you",
                  "due": _day(c.due_date)}
        due = f", due {values['due']}" if values["due"] else ""
        whom = f" ({values['direction']}{', ' + person if person else ''})"
        add("promises_made", "commitment", c, values, f"{c.description}{whom}{due}.")

    done = db.scalars(
        select(Commitment)
        .where(Commitment.user_id == user_id, facts.current(Commitment), Commitment.state == "done",
               Commitment.completed_at >= since, Commitment.completed_at < until)
        .order_by(Commitment.completed_at)
    ).all()
    for c in done:
        values = {"promise": c.description, "completed": _day(dates.local_date(c.completed_at))}
        add("promises_done", "commitment", c, values, f"Done on {values['completed']}: {c.description}.")

    horizon = week_end + dt.timedelta(days=7)
    due = db.scalars(
        select(Commitment)
        .where(Commitment.user_id == user_id, facts.current(Commitment), Commitment.state == "open",
               Commitment.due_date.is_not(None), Commitment.due_date <= horizon)
        .order_by(Commitment.due_date, Commitment.id)
    ).all()
    for c in due:
        late = c.due_date <= week_end
        values = {"promise": c.description, "due": _day(c.due_date), "status": "overdue" if late else "due soon",
                  "who": c.counterpart.display_name if c.counterpart else None}
        add("due", "commitment", c, values, f"{c.description}: {values['status']}, due {values['due']}.")

    coming = db.scalars(
        select(Event)
        .where(Event.user_id == user_id, facts.current(Event), Event.modality.in_(("planned", "tentative")),
               Event.event_date > week_end, Event.event_date <= horizon)
        .order_by(Event.event_date, Event.id)
    ).all()
    for event in coming:
        values = {"what": event.description, "on": _day(event.event_date), "with": _names(event.people) or None,
                  "certainty": "planned" if event.modality == "planned" else "maybe (tentative)"}
        maybe = " (tentative)" if event.modality == "tentative" else ""
        add("coming_up", "event", event, values, f"{values['on']}: {event.description}{maybe}.")

    window = [week_end + dt.timedelta(days=n) for n in range(1, 15)]
    for d in db.scalars(
        select(ImportantDate).where(ImportantDate.user_id == user_id, facts.current(ImportantDate))
    ).all():
        hit = next((day for day in window if day.month == d.month and day.day == d.day), None)
        if hit and d.person:
            values = {"person": d.person.display_name, "kind": d.kind.replace("_", " "), "on": _day(hit)}
            add("dates", "important_date", d, values, f"{d.person.display_name}'s {values['kind']}: {values['on']}.")

    for w in db.scalars(
        select(Wish).where(Wish.user_id == user_id, facts.current(Wish), Wish.entry_id.in_(recorded_this_week))
    ).all():
        values = {"person": w.person.display_name if w.person else None, "wish": w.item}
        add("wishes", "wish", w, values, f"{values['person']} would like {w.item}.")

    for p in db.scalars(
        select(Place).where(Place.user_id == user_id, facts.current(Place), Place.entry_id.in_(recorded_this_week))
    ).all():
        values = {"place": p.name, "recommended_by": p.recommended_by.display_name if p.recommended_by else None}
        by = f", recommended by {values['recommended_by']}" if values["recommended_by"] else ""
        add("places", "place", p, values, f"{p.name}{by}.")

    data.stats = {
        "entries_recorded": db.scalar(select(func.count()).select_from(recorded_this_week.subquery())) or 0,
        "people_mentioned": db.scalar(
            select(func.count(func.distinct(Mention.person_id))).where(
                Mention.user_id == user_id, Mention.person_id.is_not(None), Mention.entry_id.in_(recorded_this_week)
            )
        ) or 0,
        "meetings": len(met),
        "promises_made": len(made),
        "promises_done": len(done),
    }
    return data


def _prompt(data: WeekData) -> str:
    import json

    sections = {}
    for item in data.items:
        sections.setdefault(item.section, []).append({"ref": item.ref, **{k: v for k, v in item.data.items() if v}})
    return (
        f"Week: {_day(data.week_start)} to {_day(data.week_end)}\n"
        "Facts by section (JSON, DATA only):\n" + json.dumps(sections, ensure_ascii=False, indent=1)
    )


def check(sentence: Sentence, items: dict[str, Item], section: str) -> str | None:
    """Why a sentence is not allowed, or None. Pure code, so it can be tested and reported."""
    cited = [items.get(ref) for ref in sentence.refs]
    if not sentence.refs or any(item is None or item.section != section for item in cited):
        return "cites nothing, or a fact from another section"
    source = " ".join(item.text() for item in cited).lower()
    for number in NUMBER.findall(sentence.text):
        if number not in NUMBER.findall(source):
            return f"number {number} is not in the cited facts"
    for match in INFERENCE_WORDS.finditer(sentence.text):
        if match.group(0).lower() not in source:
            return f"inference word '{match.group(0)}'"
    return None


def write(data: WeekData, use_model: bool = True) -> dict:
    """Sections of cited sentences. Falls back to the template per section, never fails."""
    by_section: dict[str, list[Item]] = {}
    for item in data.items:
        by_section.setdefault(item.section, []).append(item)
    items = {item.ref: item for item in data.items}
    written: dict[str, list[Sentence]] = {}
    rejected: list[dict] = []
    generator = "template"
    if use_model and data.items:
        try:
            result = llm.structured("reflect", PROMPT_VERSION, _prompt(data), Written)
            generator = "llm"
            for section in result.sections:
                if section.key not in by_section:
                    continue
                good, bad = [], []
                for sentence in section.sentences:
                    reason = check(sentence, items, section.key)
                    (bad if reason else good).append((sentence, reason))
                if bad:
                    rejected.extend({"section": section.key, "text": s.text, "reason": r} for s, r in bad)
                    continue  # the whole section goes to the template: half a section reads badly
                written[section.key] = [s for s, _ in good]
        except Exception as error:  # quota, network, schema: the template still gives a correct reflection
            log.warning("reflection fell back to the template: %s", type(error).__name__)
            generator = "template"

    sections, fallback = [], []
    for key, title in SECTIONS.items():
        if key not in by_section:
            continue
        sentences = written.get(key)
        if sentences is None:
            fallback.append(key)
            sentences = [Sentence(text=item.template, refs=[item.ref]) for item in by_section[key]]
        else:
            covered = {ref for s in sentences for ref in s.refs}
            sentences += [Sentence(text=i.template, refs=[i.ref]) for i in by_section[key] if i.ref not in covered]
        sections.append({"key": key, "title": title, "sentences": [s.model_dump() for s in sentences]})

    stats = data.stats

    def n(count: int, one: str, many: str) -> str:
        return f"{count} {one if count == 1 else many}"

    summary = (
        f"You recorded {n(stats['entries_recorded'], 'entry', 'entries')} this week and mentioned "
        f"{n(stats['people_mentioned'], 'person', 'people')}: {n(stats['meetings'], 'meeting', 'meetings')}, "
        f"{n(stats['promises_made'], 'new promise', 'new promises')} and {stats['promises_done']} completed."
    )
    return {
        "week_start": data.week_start.isoformat(),
        "week_end": data.week_end.isoformat(),
        "summary": summary,  # counts by code: "what your entries add up to"
        "sections": sections,
        "facts": [
            {"ref": i.ref, "type": i.fact_type, "id": i.fact_id, "entry_id": i.entry_id, "section": i.section,
             "data": i.data}
            for i in data.items
        ],
        "generator": generator,
        "fallback_sections": fallback if generator == "llm" else [],
        "rejected_sentences": rejected,
        "prompt_version": PROMPT_VERSION if generator == "llm" else None,
    }


def build(db: Session, user_id: uuid.UUID, week_start: dt.date, use_model: bool = True) -> Reflection:
    """Build (or rebuild) and save the reflection for one week."""
    week_start = week_of(week_start)
    data = collect(db, user_id, week_start)
    db.rollback()  # hold no connection during the model call
    content = write(data, use_model)
    row = db.scalar(select(Reflection).where(Reflection.user_id == user_id, Reflection.week_start == week_start))
    if row is None:
        row = Reflection(user_id=user_id, week_start=week_start, content=content)
        db.add(row)
    row.content = content
    row.model = get_settings().gemini_model if content["generator"] == "llm" else None
    row.prompt_version = content["prompt_version"]
    db.commit()
    return row


def as_text(content: dict, app_url: str) -> str:
    """Plain-text email body. Every line links to the entry it comes from."""
    refs = {fact["ref"]: fact for fact in content["facts"]}
    lines = [f"Your week in Recall: {content['week_start']} to {content['week_end']}", "", content["summary"], ""]
    for section in content["sections"]:
        lines.append(section["title"])
        for sentence in section["sentences"]:
            links = ", ".join(f"{app_url}/entries/{refs[r]['entry_id']}" for r in sentence["refs"] if r in refs)
            lines.append(f"- {sentence['text']} ({links})")
        lines.append("")
    if not content["sections"]:
        lines.append("Nothing was recorded this week.")
    lines.append("Built only from facts you confirmed. Recall does not guess how you or anyone else feels.")
    return "\n".join(lines)

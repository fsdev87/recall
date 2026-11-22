"""Deterministic date logic. Nothing in this file talks to a model.

dateparser does the parsing. The code around it exists because dateparser, used bare:
  * turns vague phrases into exact dates ("March" -> the 18th of March, "2025" -> today in 2025)
  * reads "next Friday", said on a Friday, inconsistently with everyday usage
  * pushes "18 November", said on 18 November, a full year ahead when preferring the future
  * does not know "this weekend", "end of the month", "coming Friday" or Roman Urdu day words
So only recognised shapes are parsed, and anything else resolves to None instead of a guess.
"""

import calendar
import datetime as dt
import re
import warnings
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal, Protocol

import dateparser

from app.config import get_settings

Prefer = Literal["past", "future"]


class Anchor(Protocol):
    """A row of user_anchors: "Eid", "exams end", "mids", "semester start"."""

    name: str
    aliases: list[str]
    date: dt.date | None


@dataclass(frozen=True)
class Resolution:
    date: dt.date | None
    time: dt.time | None
    resolved: bool
    method: str  # which rule matched, for the date-resolution eval

WEEKDAYS = {name.lower(): i for i, name in enumerate(calendar.day_name)}
WEEKDAYS |= {"mon": 0, "tue": 1, "tues": 1, "wed": 2, "thu": 3, "thur": 3, "thurs": 3, "fri": 4}
MONTHS = {name.lower(): i for i, name in enumerate(calendar.month_name) if name}
MONTHS |= {name.lower(): i for i, name in enumerate(calendar.month_abbr) if name}
MONTHS["sept"] = 9

_WEEKDAY = "|".join(sorted(WEEKDAYS, key=len, reverse=True))
_MONTH = "|".join(sorted(MONTHS, key=len, reverse=True))
_NUMBERS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
}

# Whichever marker appears first in the sentence decides the tense.
_PAST = re.compile(
    r"\b(?:was|were|had|did|met|went|saw|ate|came|got|spent|spoke|took|flew|drove|told|been|ago|yesterday"
    r"|(?!(?:need|speed|indeed|hundred|planned|scheduled|supposed|invited|excited)\b)\w{3,}ed)\b",
    re.IGNORECASE,
)
_FUTURE = re.compile(
    r"\b(?:(?-i:will)|won't|shall|gonna|going to|plan|plans|planning|planned|scheduled|supposed to|upcoming"
    r"|need to|needs to|have to|has to|tomorrow|next(?! to\b)|coming|have an?|has an?|got an? (?:meeting|exam|appointment)"
    r"|(?:am|is|are) \w+ing|(?:is|are) on)\b"
    r"|'ll\b|'(?:m|re) \w+ing\b",
    re.IGNORECASE,
)
# "Meeting Ali on Friday" is a plan; "Meeting Ali was fun" is not.
_LEADING_GERUND = re.compile(r"^(?:meeting|seeing|visiting|having|going|flying|leaving)\b", re.IGNORECASE)


def local_date(moment: dt.datetime) -> dt.date:
    """The calendar date of a moment on the user's wall clock."""
    if moment.tzinfo is None:
        return moment.date()
    return moment.astimezone(get_settings().tz).date()


def today() -> dt.date:
    return local_date(dt.datetime.now(dt.timezone.utc))


def infer_direction(*texts: str) -> Prefer:
    """Past-tense events prefer past dates. The first text with a clear tense wins."""
    for text in texts:
        text = text.replace("’", "'").strip()
        past, future = _PAST.search(text), _FUTURE.search(text)
        if future and (not past or future.start() < past.start()):
            return "future"
        if past:
            return "past"
        if _LEADING_GERUND.search(text):
            return "future"
    return "past"


_URDU = [
    (r"\bparson\b|\bparso\b", "parson"),
    (r"\b(?:peer|somwar|somvar)\b", "monday"),
    (r"\bmangal\b", "tuesday"),
    (r"\bbudh\b", "wednesday"),
    (r"\b(?:jumerat|jumeraat|jumairaat)\b", "thursday"),
    (r"\b(?:juma|jumma|jumah|jummah|jumay|jumme|jume)\b", "friday"),
    (r"\b(?:itwaar|itwar|itvaar)\b", "sunday"),
    (r"\bagl[eiay]+ se agl[eiay]+\b", "next to next"),
    (r"\b(?:agle|agli|agla|agley|aane wale|aanay walay|anay walay)\b", "next"),
    (r"\b(?:pichle|pichli|pichla|pichlay|guzre|guzray)\b", "last"),
    (r"\b(next|last|is|iss) (?:hafte|haftay|hafta)\b", r"\1 week"),
    (r"\b(next|last|is|iss) (?:mahine|mahinay|maheene|mahina)\b", r"\1 month"),
    (r"\b(?:is|iss) (week|month|weekend|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", r"this \1"),
    (r"\b(next|last|this) month ki (\d{1,2})(?:st|nd|rd|th)?(?: tareekh| tarikh)?\b", r"\2th of \1 month"),
    (r"\b(\d{1,2}) (?:tareekh|tarikh)\b", r"\1th"),
    (r"^(?:mahine|mahinay|maheene|month) (?:ke|k|kay) (?:end|akhir|aakhir)\b", "end of month"),
    (r"^(?:hafte|haftay|week) (?:ke|k|kay) (?:end|akhir|aakhir)\b", "end of week"),
    (r"\baik\b", "1"),
    (r"\bek\b", "1"),
    (r"\bdo (?=(?:din|hafte|haftay|mahine|mahinay|days?|weeks?|months?)\b)", "2 "),
    (r"\bteen (?=(?:din|hafte|haftay|mahine|mahinay|days?|weeks?|months?)\b)", "3 "),
    (r"\bchaar? (?=(?:din|hafte|haftay|mahine|mahinay)\b)", "4 "),
    (r"\b(\d+) din\b", r"\1 days"),
    (r"\b(\d+) (?:hafte|haftay|hafta)\b", r"\1 weeks"),
    (r"\b(\d+) (?:mahine|mahinay|mahina)\b", r"\1 months"),
    (r"^(\d+ (?:day|week|month)s?) (?:baad|bad|mein|main|me)\b", r"in \1"),
    (r"^(\d+ (?:day|week|month)s?) (?:pehle|pehlay|pahle)\b", r"\1 ago"),
    (r"^(\d+ (?:day|week|month)s?) later$", r"in \1"),
    (r"^(.+?) (?:ke|k|kay|kai) (?:baad|bad)\b", r"after \1"),
    (r"^(.+?) (?:se|say) (?:pehle|pehlay|pahle)\b", r"before \1"),
    (r"^(.+?) tak\b", r"by \1"),
    (r"^(.+?) (?:ko|wale din|walay din)\b", r"\1"),
    (r"^(.+?) (?:par|pe|per)$", r"on \1"),
    (r"\b(?:subah|subha|dopahar|dopeher|shaam|sham|raat)(?: ko| mein)?\b", " "),
]


def _translate(phrase: str) -> str:
    """Roman Urdu date words in English. Phrases without any are returned as they were."""
    p = " ".join(phrase.casefold().split())
    for pattern, english in _URDU:
        p = " ".join(re.sub(pattern, english, p).split())
    return p


def _normalise(phrase: str) -> str:
    p = _translate(phrase).replace("’", "'")
    p = re.sub(r"[,!?;\"]", " ", p).strip(" .")
    p = re.sub(r"'s\b", "", p)
    p = re.sub(r"\btonight\b|\bthis (?:morning|afternoon|evening)\b", "today", p)
    p = re.sub(r"\blast night\b", "yesterday", p)
    # Only the day matters, so drop the time of day.
    p = re.sub(r"\b(?:at |around )?\d{1,2}(?:[:.]\d\d)? ?(?:am\b|pm\b|a\.m\.?|p\.m\.?|o'clock\b)", " ", p)
    p = re.sub(r"\b(?:at |around )?\d{1,2}:\d\d\b|\bat \d{1,2}\b", " ", p)
    p = re.sub(r"\b(?:in the |at )?(?:morning|afternoon|evening|night|noon|midnight)\b", " ", p)
    p = " ".join(p.split())
    p = re.sub(r"^(?:(?:by|before|on|until|till|around|about|latest by) )+", "", p)
    p = re.sub(r"^the ", "", p)
    p = re.sub(r"\ba couple(?: of)? (?=day|week|month)", "2 ", p)
    p = re.sub(r"\ban? (?=(?:day|week|month|year)\b)", "1 ", p)
    p = re.sub(r"\ba fortnight\b", "2 weeks", p)
    return re.sub(
        rf"\b({'|'.join(_NUMBERS)}) (?=(?:day|week|month|year)s?\b)",
        lambda m: f"{_NUMBERS[m[1]]} ",
        p,
    )


def _parse(text: str, base: dt.date, prefer: Prefer, *required: str) -> dt.date | None:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)  # noise from inside dateparser
        parsed = dateparser.parse(
            text,
            languages=["en"],
            settings={
                "RELATIVE_BASE": dt.datetime.combine(base, dt.time()),
                "PREFER_DATES_FROM": prefer,
                "DATE_ORDER": "DMY",
                "REQUIRE_PARTS": list(required),
                "RETURN_AS_TIMEZONE_AWARE": False,
            },
        )
    return parsed.date() if parsed and 1900 <= parsed.year <= 2100 else None


def _shift_month(day: dt.date, months: int) -> dt.date:
    """First day of the month `months` away from `day`."""
    index = day.year * 12 + day.month - 1 + months
    return dt.date(index // 12, index % 12 + 1, 1)


def _month_end(day: dt.date) -> dt.date:
    return day.replace(day=calendar.monthrange(day.year, day.month)[1])


def _week_start(day: dt.date, weeks: int = 0) -> dt.date:
    return day - dt.timedelta(days=day.weekday()) + dt.timedelta(weeks=weeks)


def _weekday(p: str, anchor: dt.date, prefer: Prefer) -> dt.date | None:
    offsets = {"last": -1, "this": 0, "next": 1}
    week_after = re.fullmatch(rf"({_WEEKDAY}) (?:of )?(last|this|next) week", p)
    week_before = re.fullmatch(rf"(last|this|next) week(?: on)? ({_WEEKDAY})", p)
    if week_after or week_before:
        day, which = week_after.groups() if week_after else reversed(week_before.groups())
        return _week_start(anchor, offsets[which]) + dt.timedelta(days=WEEKDAYS[day])

    if after_next := re.fullmatch(rf"next to next ({_WEEKDAY})", p):
        following = _weekday(f"next {after_next[1]}", anchor, "future")
        return following + dt.timedelta(weeks=1) if following else None

    qualifier = "last|past|previous|this coming|this|next|coming|upcoming"
    match = re.fullmatch(rf"(?:({qualifier}) )?({_WEEKDAY})(?: (last|next))?", p)
    if not match:
        return None
    which, day, trailing = match.groups()
    which = which or trailing
    if which in ("last", "past", "previous"):
        prefer = "past"
    elif which in ("next", "coming", "upcoming", "this coming"):
        prefer = "future"

    # Said on that same weekday, "Friday" is today but "last"/"next Friday" is a week away.
    if WEEKDAYS[day] == anchor.weekday():
        if which in (None, "this"):
            return anchor
        return anchor + dt.timedelta(weeks=-1 if prefer == "past" else 1)
    return _parse(calendar.day_name[WEEKDAYS[day]], anchor, prefer)


def _weekend(p: str, anchor: dt.date, prefer: Prefer) -> dt.date | None:
    match = re.fullmatch(r"(?:(last|this|next|coming) )?weekend", p)
    if not match:
        return None
    if match[1] in ("last", "next"):
        return _week_start(anchor, -1 if match[1] == "last" else 1) + dt.timedelta(days=5)
    if anchor.weekday() >= 5:
        return anchor
    saturday = _week_start(anchor) + dt.timedelta(days=5)
    past = prefer == "past" and match[1] != "coming"
    return saturday - dt.timedelta(weeks=1) if past else saturday


def _end_of(p: str, anchor: dt.date) -> dt.date | None:
    match = re.fullmatch(r"end of (?:the |(this|next|last) )?(week|month|year)", p)
    if not match:
        return None
    offset = {"next": 1, "last": -1}.get(match[1], 0)
    if match[2] == "week":
        return _week_start(anchor, offset) + dt.timedelta(days=6)
    if match[2] == "month":
        return _month_end(_shift_month(anchor, offset))
    return dt.date(anchor.year + offset, 12, 31)


def _ordinal(p: str, anchor: dt.date, prefer: Prefer) -> dt.date | None:
    match = re.fullmatch(r"(\d{1,2})(?:st|nd|rd|th)(?: of (?:the month|(this|next|last) month))?", p)
    if not match or not 1 <= int(match[1]) <= 31:
        return None
    day = int(match[1])
    if match[2]:
        first = _shift_month(anchor, {"last": -1, "this": 0, "next": 1}[match[2]])
        return first.replace(day=day) if day <= _month_end(first).day else None
    step = 1 if prefer == "future" else -1
    for n in range(13):  # some months have no 31st
        first = _shift_month(anchor, n * step)
        if day <= _month_end(first).day:
            candidate = first.replace(day=day)
            if (candidate - anchor).days * step >= 0:
                return candidate
    return None


def _calendar_date(p: str, anchor: dt.date, prefer: Prefer) -> dt.date | None:
    if re.fullmatch(r"\d{4}-\d\d-\d\d", p):
        return dt.date.fromisoformat(p)
    named = re.search(rf"\b(?:{_MONTH})\b", p) and re.search(r"\b\d{1,2}(?:st|nd|rd|th)?\b", p)
    numeric = re.fullmatch(r"\d{1,2}[/-]\d{1,2}(?:[/-](?:\d{2}|\d{4}))?", p)
    if not (named or numeric):
        return None
    # Step back a day when preferring the future, so that today's own date still counts as upcoming.
    base = anchor - dt.timedelta(days=1) if prefer == "future" else anchor
    return _parse(p, base, prefer, "day", "month")


def _relative(p: str, anchor: dt.date, prefer: Prefer) -> dt.date | None:
    urdu = {"aaj": 0, "kal": 1, "parson": 2, "parso": 2}
    if p in urdu:  # kal and parson point either way; the tense decides
        return anchor + dt.timedelta(days=urdu[p] * (1 if prefer == "future" else -1))
    if re.fullmatch(r"today|yesterday|tomorrow|day before yesterday|day after tomorrow", p):
        return _parse(p, anchor, prefer)
    # "next week" is defined as that week's Monday. "last week" and "next month" name no single day.
    if p in ("next week", "next to next week"):
        return _week_start(anchor, 2 if p.startswith("next to") else 1)
    unit = r"(\d{1,4}) (day|week|month|year)s?"
    if match := re.fullmatch(rf"{unit} (?:ago|back|earlier)", p):
        return _parse(f"{match[1]} {match[2]}s ago", anchor, "past")
    if match := re.fullmatch(rf"(?:in|within) {unit}", p) or re.fullmatch(rf"{unit} from (?:now|today)", p):
        return _parse(f"in {match[1]} {match[2]}s", anchor, "future")
    return None


def _squash(phrase: str) -> str:
    return " ".join(re.sub(r"[,!?;\"]", " ", phrase.casefold()).split()).strip(" .")


def _anchor_day(phrase: str, anchors: Iterable[Anchor]) -> tuple[bool, dt.date | None]:
    """(phrase names an anchor, its day). "after Eid" is the day after, "before mids" the day before."""
    pattern = (
        r"(?:(?:just|right) )?(?:(after|before|by|until|till|on|at|during|since) )?(?:(?:the|my|our) )?(.+)"
    )
    if not (match := re.fullmatch(pattern, _squash(_translate(phrase)))):
        return False, None
    relation, name = match.groups()
    name = re.sub(r" (?:holidays|break|chutti|chuttiyan)$", "", name)
    named = [a for a in anchors if name in {_squash(a.name), *map(_squash, a.aliases or [])}]
    if not named:
        return False, None
    anchor = named[0]
    if len(named) > 1 or not anchor.date:
        return True, None
    # The "exams end" anchor answers "after exams", but says nothing about when exams begin.
    if _squash(anchor.name).endswith(" end") and "end" not in name.split() and relation != "after":
        return True, None
    offset = {"after": 1, "before": -1}.get(relation, 0)
    return True, anchor.date + dt.timedelta(days=offset)


def _resolve_day(
    phrase: str | None, recorded_at: dt.datetime, prefer: Prefer, anchors: Iterable[Anchor]
) -> tuple[dt.date | None, str]:
    if not phrase:
        return None, "no_phrase"
    said_on = local_date(recorded_at)

    named, day = _anchor_day(phrase, anchors)
    if named:
        if not day:
            return None, "anchor_unset"
        # An anchor on the wrong side of the entry, or over a year away, is some other year's Eid.
        ahead = (day - said_on).days * (1 if prefer == "future" else -1)
        return (day, "anchor") if 0 <= ahead <= 366 else (None, "anchor_out_of_range")

    p = _normalise(phrase)
    if not p:
        return None, "unresolved"
    rules = (
        ("weekday", lambda: _weekday(p, said_on, prefer)),
        ("weekend", lambda: _weekend(p, said_on, prefer)),
        ("end_of", lambda: _end_of(p, said_on)),
        ("ordinal", lambda: _ordinal(p, said_on, prefer)),
        ("explicit", lambda: _calendar_date(p, said_on, prefer)),
        ("relative", lambda: _relative(p, said_on, prefer)),
    )
    try:
        for method, rule in rules:
            if found := rule():
                return found, method
    except (ValueError, OverflowError):
        pass
    return None, "unresolved"


def resolve_time(phrase: str | None) -> dt.time | None:
    """Only unambiguous times: "5pm", "17:30", "noon". A bare "at 5" could be morning or evening."""
    text = (phrase or "").casefold()
    # An hour with an evening word can only mean one thing. A bare "5 baje" stays empty.
    if match := re.search(r"\b(?:shaam|sham) (?:ko |ke )?([4-9])(?:[:.](\d\d))?\b", text) or re.search(
        r"\b([4-9])(?:[:.]([0-5]\d))? (?:in the evening|shaam)\b", text
    ):
        if int(match[2] or 0) < 60:
            return dt.time(int(match[1]) + 12, int(match[2] or 0))
    if match := re.search(r"\b(\d{1,2})(?:[:.](\d\d))? ?(am\b|pm\b|a\.m\.?|p\.m\.?)", text):
        hour, minute = int(match[1]), int(match[2] or 0)
        if 1 <= hour <= 12 and minute < 60:
            return dt.time(hour % 12 + (12 if match[3].startswith("p") else 0), minute)
        return None
    if match := re.search(r"\b(0\d|1[3-9]|2[0-3]):([0-5]\d)\b", text):
        return dt.time(int(match[1]), int(match[2]))
    if re.search(r"\bnoon\b", text):
        return dt.time(12)
    return None


def resolve(
    phrase: str | None,
    recorded_at: dt.datetime,
    prefer: Prefer = "past",
    anchors: Iterable[Anchor] = (),
    time_phrase: str | None = None,
) -> Resolution:
    """SPEC 6.3. If it cannot be pinned to a day, resolved is False and nothing is guessed."""
    day, method = _resolve_day(phrase, recorded_at, prefer, anchors)
    return Resolution(day, resolve_time(time_phrase) or resolve_time(phrase), day is not None, method)


def resolve_date(
    phrase: str | None, recorded_at: dt.datetime, prefer: Prefer = "past", anchors: Iterable[Anchor] = ()
) -> dt.date | None:
    return _resolve_day(phrase, recorded_at, prefer, anchors)[0]


def resolve_correction(
    phrase: str, old: dt.date | None, now: dt.datetime, prefer: Prefer = "past", anchors: Iterable[Anchor] = ()
) -> dt.date | None:
    """ "Wednesday, not Tuesday" means the Wednesday beside the Tuesday on record, not beside today."""
    p = _normalise(phrase)
    if old:
        if p in WEEKDAYS:
            shift = (WEEKDAYS[p] - old.weekday()) % 7
            return old + dt.timedelta(days=shift if shift <= 3 else shift - 7)
        day_only = re.fullmatch(r"\d{1,2}(?:st|nd|rd|th)", p)
        if day_only or (re.search(rf"\b(?:{_MONTH})\b", p) and not re.search(r"\b\d{4}\b", p)):
            base = dt.datetime.combine(old, dt.time(12))  # naive, so already the user's wall clock
            found = {resolve_date(phrase, base, side) for side in ("past", "future")} - {None}
            if found:
                return min(found, key=lambda day: (abs((day - old).days), day))
    return resolve_date(phrase, now, prefer, anchors)


# ---------- Dates and times as printed on posters and tickets (SPEC 6.8) ----------

_TO = r"\s*(?:-|–|—|to|till|until|&|and)\s*"


def resolve_printed(phrase: str | None, recorded_at: dt.datetime, anchors: Iterable[Anchor] = ()) -> Resolution:
    """Resolved against the upload time, forwards. A range is its first day."""
    if not phrase:
        return Resolution(None, None, False, "no_phrase")
    text = " ".join(phrase.casefold().split())
    text = re.sub(r"^(?:date|dated|when|on)\s*:\s*", "", text)
    text = re.sub(r"\b(\d{1,2})\.(\d{1,2})\.(\d{4}|\d{2})\b", r"\1/\2/\3", text)
    text = re.sub(rf"^(?:{_WEEKDAY}|sat|sun)\b[\s,.|-]+(?=.*\d)", "", text)
    day, month, year = r"(\d{1,2})(?:st|nd|rd|th)?", rf"({_MONTH})\.?", r"(?:,?\s*(\d{4}))?"
    if match := re.match(rf"{day}{_TO}\d{{1,2}}(?:st|nd|rd|th)?\s+{month}{year}", text):  # 28-30 November
        text = " ".join(part for part in match.groups() if part)
    elif match := re.match(rf"{month}\s+{day}{_TO}\d{{1,2}}(?:st|nd|rd|th)?{year}(?!\d)", text):  # Nov 28-30
        text = " ".join(part for part in (match[2], match[1], match[3]) if part)
    elif match := re.match(rf"{day}\s+{month}{year}{_TO}\d{{1,2}}\S*\s+(?:{_MONTH})\.?{year}", text):  # 28 Nov - 2 Dec
        text = " ".join(part for part in (match[1], match[2], match[3] or match[4]) if part)
    text = re.sub(r"(?<=[a-z])\.(?=\s|,|$)", "", text)
    return resolve(text, recorded_at, "future", anchors)


def resolve_printed_time(text: str | None) -> dt.time | None:
    """The start of a printed time: "7-10 PM" is 19:00 and "11 - 2 pm" is 11:00."""
    value = " ".join((text or "").casefold().split())
    start, end = r"(\d{1,2})(?:[:.](\d\d))?", r"(\d{1,2})(?:[:.](\d\d))?\s?([ap])\.?m\b"
    if match := re.search(rf"(?<![\d:.]){start}{_TO}{end}", value):
        first, last, half = int(match[1]), int(match[3]), match[5]
        if 1 <= first <= 12 and 1 <= last <= 12 and int(match[2] or 0) < 60:
            if first % 12 > last % 12:
                half = "a" if half == "p" else "p"  # the range crosses noon or midnight
            return dt.time(first % 12 + (12 if half == "p" else 0), int(match[2] or 0))
    if match := re.fullmatch(r"([01]\d|2[0-3])([0-5]\d) ?(?:hrs|hours|h)", value):
        return dt.time(int(match[1]), int(match[2]))
    return resolve_time(text)


def resolve_month_day(
    phrase: str, recorded_at: dt.datetime, prefer: Prefer = "future"
) -> tuple[int, int, int | None] | None:
    """(month, day, year) for an important date. The year only if it was actually said."""
    p = _normalise(phrase)
    if re.fullmatch(r"\d{1,2}(?:st|nd|rd|th)", p):
        return None
    if re.search(r"\bweekend\b|\bend of\b|^(?:next|last|next to next) (?:week|month)$|\bmonths?$|\byears?$", p):
        return None
    if found := resolve_date(phrase, recorded_at, prefer):
        return found.month, found.day, found.year if re.search(rf"\b{found.year}\b", phrase) else None
    return None


def next_occurrence(month: int, day: int, on: dt.date) -> dt.date:
    """Next occurrence on or after `on`. 29 February falls on the 28th in common years."""
    for year in (on.year, on.year + 1):
        candidate = dt.date(year, month, min(day, calendar.monthrange(year, month)[1]))
        if candidate >= on:
            return candidate
    raise AssertionError("unreachable")


def resolve_period(phrase: str, now: dt.datetime, prefer: Prefer = "past") -> tuple[dt.date, dt.date] | None:
    """An inclusive date range for a phrase used in a question ("last month", "since March")."""
    anchor, p = local_date(now), _normalise(phrase)
    p = re.sub(r"^(?:in|during|over|for|from|between) (?:the )?(?!\d)", "", p)
    if p.startswith("since "):
        start = resolve_period(p.removeprefix("since "), now, "past")
        return (start[0], anchor) if start else None
    try:
        if match := re.fullmatch(r"(this|last|next) (week|month|year)", p):
            offset = {"last": -1, "this": 0, "next": 1}[match[1]]
            if match[2] == "week":
                start = _week_start(anchor, offset)
                return start, start + dt.timedelta(days=6)
            if match[2] == "month":
                start = _shift_month(anchor, offset)
                return start, _month_end(start)
            return dt.date(anchor.year + offset, 1, 1), dt.date(anchor.year + offset, 12, 31)
        if match := re.fullmatch(r"(past|last|previous|next|coming) (?:(\d{1,4}) )?(day|week|month|year)s?", p):
            count, unit = int(match[2] or 1), match[3]
            if match[1] in ("next", "coming"):
                end = _parse(f"in {count} {unit}s", anchor, "future")
                return (anchor, end) if end else None
            start = _parse(f"{count} {unit}s ago", anchor, "past")
            return (start, anchor) if start else None
        if match := re.fullmatch(r"(last|this|next) weekend", p):
            saturday = _week_start(anchor, {"last": -1, "this": 0, "next": 1}[match[1]]) + dt.timedelta(days=5)
            return saturday, saturday + dt.timedelta(days=1)
        if match := re.fullmatch(rf"(?:(last|next) )?({_MONTH})(?: (\d{{4}}))?", p):
            month = MONTHS[match[2]]
            year = int(match[3]) if match[3] else anchor.year
            if not match[3]:
                if match[1] == "last" and month >= anchor.month:
                    year -= 1
                elif match[1] == "next" and month <= anchor.month:
                    year += 1
                elif not match[1] and prefer == "past" and month > anchor.month:
                    year -= 1
                elif not match[1] and prefer == "future" and month < anchor.month:
                    year += 1
            start = dt.date(year, month, 1)
            return start, _month_end(start)
        if re.fullmatch(r"(?:19|20)\d\d", p):
            return dt.date(int(p), 1, 1), dt.date(int(p), 12, 31)
    except (ValueError, OverflowError):
        return None
    day = resolve_date(phrase, now, prefer)
    return (day, day) if day else None


def resolve_time_range(
    phrase: str, now: dt.datetime, prefer: Prefer = "past", anchors: Iterable[Anchor] = ()
) -> tuple[dt.date | None, dt.date | None] | None:
    """SPEC 7.2: the time phrase of a question as inclusive bounds. None in a bound means open."""

    def span(text: str) -> tuple[dt.date, dt.date] | None:
        named, day = _anchor_day(text, anchors)
        if named:
            return (day, day) if day else None
        return resolve_period(text, now, prefer)

    p, today_ = _squash(phrase), local_date(now)
    if match := re.fullmatch(r"between (.+?) and (.+)|from (.+?) (?:to|until|till) (.+)", p):
        first, second = span(match[1] or match[3]), span(match[2] or match[4])
        return (first[0], second[1]) if first and second and first[0] <= second[1] else None
    if re.fullmatch(r"\d{1,3}(?: (?:day|week|month)s?)?", p) and prefer == "future":
        return span(f"next {p} days" if p.isdigit() else f"next {p}")
    if match := re.fullmatch(r"(since|after|before|by|until|till|up to) (.+)", p):
        word, rest = match.groups()
        if not (found := span(rest)):
            return None
        low, high = found
        if word == "since":
            return low, today_
        if word == "before":
            return None, low - dt.timedelta(days=1)
        if word == "after":
            start = high + dt.timedelta(days=1)
            return start, today_ if prefer == "past" and start <= today_ else None
        return None, high
    return span(phrase)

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
from typing import Literal

import dateparser

from app.config import get_settings

Prefer = Literal["past", "future"]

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


def _normalise(phrase: str) -> str:
    p = phrase.casefold().replace("’", "'")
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
    if re.fullmatch(r"(?:next|last) (?:week|month)", p):
        return _parse(p, anchor, prefer)
    unit = r"(\d{1,4}) (day|week|month|year)s?"
    if match := re.fullmatch(rf"{unit} (?:ago|back|earlier)", p):
        return _parse(f"{match[1]} {match[2]}s ago", anchor, "past")
    if match := re.fullmatch(rf"(?:in|within) {unit}", p) or re.fullmatch(rf"{unit} from (?:now|today)", p):
        return _parse(f"in {match[1]} {match[2]}s", anchor, "future")
    return None


def resolve_date(phrase: str | None, recorded_at: dt.datetime, prefer: Prefer = "past") -> dt.date | None:
    """Turn a phrase into a date, anchored on when it was said. None means "not a specific date"."""
    if not phrase:
        return None
    anchor, p = local_date(recorded_at), _normalise(phrase)
    if not p:
        return None
    try:
        return (
            _weekday(p, anchor, prefer)
            or _weekend(p, anchor, prefer)
            or _end_of(p, anchor)
            or _ordinal(p, anchor, prefer)
            or _calendar_date(p, anchor, prefer)
            or _relative(p, anchor, prefer)
        )
    except (ValueError, OverflowError):
        return None


def resolve_birthday(
    phrase: str, recorded_at: dt.datetime, prefer: Prefer = "future"
) -> tuple[int, int] | None:
    """(month, day), or None when the phrase does not pin down a single day."""
    p = _normalise(phrase)
    if re.fullmatch(r"\d{1,2}(?:st|nd|rd|th)", p):
        return None
    if re.search(r"\bweekend\b|\bend of\b|^(?:next|last) (?:week|month)$|\bmonths?$|\byears?$", p):
        return None
    if found := resolve_date(phrase, recorded_at, prefer):
        return found.month, found.day
    return None


def next_birthday(month: int, day: int, on: dt.date) -> dt.date:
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

"""The calendar arithmetic behind the gold labels.

Deliberately separate from backend/app/services/dates.py and imports nothing from the app: gold written by
the code under test would make the date evaluation circular. A rule states what the phrase means, so a
human can check it beside the phrase.

    +N, -N       N days from the recording
    f:fri        Friday, today if it is one              p:fri   the same, backwards
    nx:fri       the first Friday after the recording    pv:fri  the last one before it
    nn:fri       one week after nx:fri ("next to next")
    nw           Monday of next week                     nw:fri  that week's Friday
    eow eom eonm end of this week, this month, next month
    dom:28       the next 28th (today counts)
    wknd         the coming Saturday                     wknd-1  last weekend's Saturday
    a+:NAME      the day after an anchor                 a-:NAME the day before, a0:NAME the day itself
    YYYY-MM-DD   that date
    ?            cannot be pinned to a day: gold is null
"""

import calendar
import datetime as dt
import re

DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def _add_months(day: dt.date, months: int) -> dt.date:
    month = day.month - 1 + months
    year, month = day.year + month // 12, month % 12 + 1
    return dt.date(year, month, 1)


def _last_of_month(day: dt.date) -> dt.date:
    return day.replace(day=calendar.monthrange(day.year, day.month)[1])


def day_of(rule: str, said_on: dt.date, anchors: dict[str, dt.date | None]) -> dt.date | None:
    one = dt.timedelta(days=1)
    if rule == "?":
        return None
    if re.fullmatch(r"[+-]\d+", rule):
        return said_on + int(rule) * one
    if match := re.fullmatch(r"(f|p|nx|pv|nn):(\w{3})", rule):
        how, wanted = match[1], DAYS.index(match[2])
        ahead, behind = (wanted - said_on.weekday()) % 7, (said_on.weekday() - wanted) % 7
        if how == "f":
            return said_on + ahead * one
        if how == "p":
            return said_on - behind * one
        if how == "pv":
            return said_on - (behind or 7) * one
        return said_on + ((ahead or 7) + (7 if how == "nn" else 0)) * one
    if match := re.fullmatch(r"nw(?::(\w{3}))?", rule):
        monday = said_on + (7 - said_on.weekday()) * one
        return monday + (DAYS.index(match[1]) if match[1] else 0) * one
    if rule == "eow":
        return said_on + (6 - said_on.weekday()) * one
    if rule == "eom":
        return _last_of_month(said_on)
    if rule == "eonm":
        return _last_of_month(_add_months(said_on, 1))
    if match := re.fullmatch(r"dom:(\d+)", rule):
        wanted = int(match[1])
        for offset in range(4):
            first = _add_months(said_on, offset)
            if wanted <= _last_of_month(first).day and first.replace(day=wanted) >= said_on:
                return first.replace(day=wanted)
    if rule == "wknd":
        return said_on if said_on.weekday() >= 5 else said_on + (5 - said_on.weekday()) * one
    if rule == "wknd-1":
        return said_on - (said_on.weekday() + 2) * one
    if match := re.fullmatch(r"a([+0-]):(.+)", rule):
        if not (anchor := anchors[match[2]]):
            return None
        return anchor + {"+": 1, "0": 0, "-": -1}[match[1]] * one
    if re.fullmatch(r"\d{4}-\d\d-\d\d", rule):
        return dt.date.fromisoformat(rule)
    raise ValueError(f"unknown date rule {rule!r}")


def phrase_type(rule: str) -> str:
    for kind, pattern in (
        ("unresolvable", r"\?"),
        ("relative_day", r"[+-][012]"),
        ("offset", r"[+-]\d+"),
        ("next_to_next", r"nn:.*"),
        ("weekday", r"(f|p|nx|pv):.*"),
        ("week", r"nw.*|eow|wknd.*"),
        ("month", r"eom|eonm|dom:\d+"),
        ("anchor", r"a[+0-]:.*"),
        ("explicit", r"\d{4}-\d\d-\d\d|\d\d-\d\d"),
    ):
        if re.fullmatch(pattern, rule):
            return kind
    raise ValueError(rule)


def next_yearly(month: int, day: int, on: dt.date) -> dt.date:
    for year in (on.year, on.year + 1):
        found = dt.date(year, month, min(day, calendar.monthrange(year, month)[1]))
        if found >= on:
            return found
    raise AssertionError("unreachable")


def nearest_weekday(name: str, old: dt.date) -> dt.date:
    """ "It was Wednesday, not Tuesday": the Wednesday closest to the date on record."""
    options = [old + dt.timedelta(days=n) for n in range(-3, 4)]
    return next(day for day in options if day.weekday() == DAYS.index(name))


def words(day: dt.date) -> str:
    return f"{day:%A} {day.day} {day:%B %Y}"

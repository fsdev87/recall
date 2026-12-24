import datetime as dt
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from app.services import dates

PKT = ZoneInfo("Asia/Karachi")
WED = dt.datetime(2026, 11, 18, 10, tzinfo=PKT)
FRI = dt.datetime(2026, 11, 20, 10, tzinfo=PKT)


@pytest.mark.parametrize(
    "phrase, expected",
    [
        ("today", "2026-11-18"),
        ("Yesterday", "2026-11-17"),
        ("tomorrow", "2026-11-19"),
        ("the day before yesterday", "2026-11-16"),
        ("day after tomorrow", "2026-11-20"),
        ("tonight", "2026-11-18"),
        ("last night", "2026-11-17"),
        ("this morning", "2026-11-18"),
        ("tomorrow morning", "2026-11-19"),
        ("tomorrow at 5pm", "2026-11-19"),
        ("yesterday at 14:30", "2026-11-17"),
        ("last Tuesday", "2026-11-17"),
        ("last Tuesday night", "2026-11-17"),
        ("Last Tuesday.", "2026-11-17"),
        ("Tuesday last week", "2026-11-10"),
        ("last week on Friday", "2026-11-13"),
        ("Friday next week", "2026-11-27"),
        ("3 days ago", "2026-11-15"),
        ("three days ago", "2026-11-15"),
        ("two weeks back", "2026-11-04"),
        ("a week ago", "2026-11-11"),
        ("a couple of days ago", "2026-11-16"),
        ("in two weeks", "2026-12-02"),
        ("within 3 days", "2026-11-21"),
        ("two weeks from now", "2026-12-02"),
        ("10 days from today", "2026-11-28"),
        ("next week", "2026-11-23"),
        ("next to next week", "2026-11-30"),
        ("next to next Friday", "2026-11-27"),
        ("next Friday", "2026-11-20"),
        ("coming Friday", "2026-11-20"),
        ("next weekend", "2026-11-28"),
        ("last weekend", "2026-11-14"),
        ("end of the month", "2026-11-30"),
        ("by the end of the month", "2026-11-30"),
        ("end of next month", "2026-12-31"),
        ("end of the week", "2026-11-22"),
        ("15th of next month", "2026-12-15"),
        ("15 March 2027", "2027-03-15"),
        ("March 5th, 2027", "2027-03-05"),
        ("05/03/2026", "2026-03-05"),
        ("2026-12-05", "2026-12-05"),
    ],
)
def test_phrases_that_do_not_depend_on_tense(phrase, expected):
    assert dates.resolve_date(phrase, WED) == dt.date.fromisoformat(expected)


@pytest.mark.parametrize(
    "phrase, past, future",
    [
        ("Tuesday", "2026-11-17", "2026-11-24"),
        ("on Tuesday", "2026-11-17", "2026-11-24"),
        ("this Tuesday", "2026-11-17", "2026-11-24"),
        ("by Friday", "2026-11-13", "2026-11-20"),
        ("Friday evening", "2026-11-13", "2026-11-20"),
        ("Wednesday", "2026-11-18", "2026-11-18"),
        ("5th March", "2026-03-05", "2027-03-05"),
        ("25 December", "2025-12-25", "2026-12-25"),
        ("Monday, 23 November", "2025-11-23", "2026-11-23"),
        ("18 November", "2026-11-18", "2026-11-18"),
        ("the 5th", "2026-11-05", "2026-12-05"),
        ("the 25th", "2026-10-25", "2026-11-25"),
        ("31st", "2026-10-31", "2026-12-31"),
        ("this weekend", "2026-11-14", "2026-11-21"),
        ("29 February", "2024-02-29", "2028-02-29"),
        ("kal", "2026-11-17", "2026-11-19"),
        ("parson", "2026-11-16", "2026-11-20"),
    ],
)
def test_ambiguous_phrases_follow_tense(phrase, past, future):
    assert dates.resolve_date(phrase, WED, "past") == dt.date.fromisoformat(past)
    assert dates.resolve_date(phrase, WED, "future") == dt.date.fromisoformat(future)


@pytest.mark.parametrize(
    "phrase",
    [
        None, "", "  ", "soon", "sometime", "someday", "March", "in March", "may", "sat", "2025",
        "next year", "12", "before Eid", "5pm", "31 April", "30 February", "32nd", "in 9999 years",
        "a few days ago", "banana", "last week", "last month", "next month",
    ],
)
def test_vague_or_invalid_phrases_are_not_guessed(phrase):
    assert dates.resolve_date(phrase, WED) is None


@pytest.mark.parametrize(
    "phrase, expected",
    [("Friday", "2026-11-20"), ("last Friday", "2026-11-13"), ("next Friday", "2026-11-27")],
)
def test_weekday_said_on_that_weekday(phrase, expected):
    assert dates.resolve_date(phrase, FRI) == dt.date.fromisoformat(expected)


def test_anchor_is_the_recording_not_today():
    old_note = dt.datetime(2020, 1, 1, 9, tzinfo=PKT)
    assert dates.resolve_date("yesterday", old_note) == dt.date(2019, 12, 31)


def test_anchor_uses_the_local_date_not_the_utc_date():
    late_utc = dt.datetime(2026, 11, 17, 21, tzinfo=dt.timezone.utc)  # 02:00 on the 18th in Karachi
    assert dates.resolve_date("today", late_utc) == dt.date(2026, 11, 18)


@pytest.mark.parametrize(
    "text, expected",
    [
        ("I met Ali on Tuesday", "past"),
        ("had lunch with Sara on Friday", "past"),
        ("We visited Lahore", "past"),
        ("I met Sana who is going to Karachi", "past"),
        ("I met Will on Friday", "past"),
        ("I'm meeting Ali on Friday", "future"),
        ("I’m meeting Ali on Friday", "future"),
        ("I'll see Hamza on Monday", "future"),
        ("we are going to Murree", "future"),
        ("I have an exam on Monday", "future"),
        ("meeting Ali on Friday", "future"),
        ("I need to visit the bank", "future"),
        ("Ali on Friday", "past"),
        ("sat next to Ali at dinner", "past"),
        ("Will came over on Friday", "past"),
        ("meeting Ali was fun", "past"),
    ],
)
def test_infer_direction(text, expected):
    assert dates.infer_direction(text) == expected


def test_infer_direction_falls_back_to_the_sentence():
    assert dates.infer_direction("Ali on Friday", "I will see Ali on Friday") == "future"


@pytest.mark.parametrize(
    "phrase, expected",
    [
        ("5th March", (3, 5)),
        ("March 5", (3, 5)),
        ("14/03/1999", (3, 14)),
        ("29 February", (2, 29)),
        ("18 November", (11, 18)),
        ("tomorrow", (11, 19)),
        ("next Friday", (11, 20)),
        ("in 3 days", (11, 21)),
        ("March", None),
        ("the 5th", None),
        ("next month", None),
        ("next week", None),
        ("in two months", None),
        ("this weekend", None),
        ("end of the month", None),
    ],
)
def test_resolve_month_day(phrase, expected):
    found = dates.resolve_month_day(phrase, WED)
    assert (found[:2] if found else None) == expected


@pytest.mark.parametrize(
    "month, day, on, expected",
    [
        (11, 18, "2026-11-18", "2026-11-18"),
        (11, 17, "2026-11-18", "2027-11-17"),
        (1, 1, "2026-12-31", "2027-01-01"),
        (2, 29, "2027-01-10", "2027-02-28"),
        (2, 29, "2028-01-10", "2028-02-29"),
        (2, 29, "2027-03-01", "2028-02-29"),
    ],
)
def test_next_occurrence(month, day, on, expected):
    assert dates.next_occurrence(month, day, dt.date.fromisoformat(on)) == dt.date.fromisoformat(expected)


@pytest.mark.parametrize(
    "phrase, start, end",
    [
        ("this week", "2026-11-16", "2026-11-22"),
        ("last week", "2026-11-09", "2026-11-15"),
        ("next week", "2026-11-23", "2026-11-29"),
        ("last month", "2026-10-01", "2026-10-31"),
        ("this year", "2026-01-01", "2026-12-31"),
        ("last 7 days", "2026-11-11", "2026-11-18"),
        ("the past week", "2026-11-11", "2026-11-18"),
        ("next 30 days", "2026-11-18", "2026-12-18"),
        ("last weekend", "2026-11-14", "2026-11-15"),
        ("in March", "2026-03-01", "2026-03-31"),
        ("December", "2025-12-01", "2025-12-31"),
        ("2025", "2025-01-01", "2025-12-31"),
        ("since March", "2026-03-01", "2026-11-18"),
        ("yesterday", "2026-11-17", "2026-11-17"),
    ],
)
def test_resolve_period(phrase, start, end):
    expected = (dt.date.fromisoformat(start), dt.date.fromisoformat(end))
    assert dates.resolve_period(phrase, WED) == expected


def test_resolve_period_unknown():
    assert dates.resolve_period("before Eid", WED) is None


# ---------- Ranges and relative dates ----------

ANCHORS = [
    SimpleNamespace(name="Eid", aliases=[], date=dt.date(2026, 11, 25)),
    SimpleNamespace(name="exams end", aliases=["exams", "end of exams"], date=dt.date(2026, 12, 10)),
    SimpleNamespace(name="mids", aliases=["midterms"], date=dt.date(2026, 10, 5)),
    SimpleNamespace(name="semester start", aliases=[], date=None),
]


@pytest.mark.parametrize(
    "phrase, prefer, expected, method",
    [
        ("after Eid", "future", "2026-11-26", "anchor"),
        ("before Eid", "future", "2026-11-24", "anchor"),
        ("on Eid", "future", "2026-11-25", "anchor"),
        ("after exams", "future", "2026-12-11", "anchor"),
        ("end of exams", "future", "2026-12-10", "anchor"),
        ("before exams", "future", None, "anchor_unset"),
        ("before midterms", "past", "2026-10-04", "anchor"),
        ("before mids", "future", None, "anchor_out_of_range"),
        ("after semester start", "future", None, "anchor_unset"),
        ("Friday", "future", "2026-11-20", "weekday"),
        ("banana", "future", None, "unresolved"),
        (None, "future", None, "no_phrase"),
    ],
)
def test_resolve_reports_method_and_uses_anchors(phrase, prefer, expected, method):
    result = dates.resolve(phrase, WED, prefer, ANCHORS)
    assert result.date == (dt.date.fromisoformat(expected) if expected else None)
    assert (result.resolved, result.method) == (expected is not None, method)


def test_next_to_next_weekday_said_on_that_weekday():
    assert dates.resolve_date("next to next Friday", FRI) == dt.date(2026, 12, 4)


@pytest.mark.parametrize(
    "phrase, expected",
    [
        ("5pm", "17:00"),
        ("5:30 pm", "17:30"),
        ("9 a.m.", "09:00"),
        ("12am", "00:00"),
        ("12 pm", "12:00"),
        ("17:45", "17:45"),
        ("noon", "12:00"),
        ("at 5", None),
        ("5:30", None),
        ("afternoon", None),
        ("13pm", None),
        (None, None),
    ],
)
def test_resolve_time(phrase, expected):
    assert dates.resolve_time(phrase) == (dt.time.fromisoformat(expected) if expected else None)


def test_resolve_takes_the_time_from_either_phrase():
    assert dates.resolve("tomorrow at 5pm", WED).time == dt.time(17)
    assert dates.resolve("tomorrow", WED, time_phrase="noon").time == dt.time(12)


def test_important_date_year_only_when_said():
    assert dates.resolve_month_day("14 March 1999", WED) == (3, 14, 1999)
    assert dates.resolve_month_day("14 March", WED) == (3, 14, None)


@pytest.mark.parametrize(
    "phrase, prefer, start, end",
    [
        ("last month", "past", "2026-10-01", "2026-10-31"),
        ("since October", "past", "2026-10-01", "2026-11-18"),
        ("after October", "past", "2026-11-01", "2026-11-18"),
        ("before November", "past", None, "2026-10-31"),
        ("between October and November", "past", "2026-10-01", "2026-11-30"),
        ("from March to May", "past", "2026-03-01", "2026-05-31"),
        ("by Friday", "future", None, "2026-11-20"),
        ("after Friday", "future", "2026-11-21", None),
        ("30", "future", "2026-11-18", "2026-12-18"),
        ("before Eid", "future", None, "2026-11-24"),
    ],
)
def test_resolve_time_range(phrase, prefer, start, end):
    expected = tuple(dt.date.fromisoformat(x) if x else None for x in (start, end))
    assert dates.resolve_time_range(phrase, WED, prefer, ANCHORS) == expected


def test_resolve_time_range_never_guesses():
    assert dates.resolve_time_range("after semester start", WED, "future", ANCHORS) is None
    assert dates.resolve_time_range("soonish", WED) is None


# ---------- Roman Urdu ----------


@pytest.mark.parametrize(
    "phrase, prefer, expected",
    [
        ("kal", "past", "2026-11-17"),
        ("kal raat", "past", "2026-11-17"),
        ("kal subah", "future", "2026-11-19"),
        ("parso", "future", "2026-11-20"),
        ("aaj shaam", "future", "2026-11-18"),
        ("agle Jumay ko", "future", "2026-11-20"),
        ("pichle Mangal", "past", "2026-11-17"),
        ("agle se agle jumay", "future", "2026-11-27"),
        ("Peer ko", "future", "2026-11-23"),
        ("Jumeraat tak", "future", "2026-11-19"),
        ("itwaar", "past", "2026-11-15"),
        ("agle hafte", "future", "2026-11-23"),
        ("do hafte baad", "future", "2026-12-02"),
        ("teen din pehle", "past", "2026-11-15"),
        ("mahine ke end tak", "future", "2026-11-30"),
        ("25 tareekh ko", "future", "2026-11-25"),
        ("Eid ke baad", "future", "2026-11-26"),
        ("Eid se pehle", "future", "2026-11-24"),
        ("exams ke baad", "future", "2026-12-11"),
    ],
)
def test_roman_urdu(phrase, prefer, expected):
    assert dates.resolve(phrase, WED, prefer, ANCHORS).date == dt.date.fromisoformat(expected)


@pytest.mark.parametrize("phrase", ["pichle hafte", "kuch din baad", "agle mahine", "semester start ke baad", "kabhi"])
def test_vague_roman_urdu_is_not_guessed(phrase):
    assert not dates.resolve(phrase, WED, "future", ANCHORS).resolved


@pytest.mark.parametrize(
    "phrase, expected", [("shaam 5 baje", "17:00"), ("7:30 in the evening", "19:30"), ("5 baje", None)]
)
def test_evening_times(phrase, expected):
    assert dates.resolve_time(phrase) == (dt.time.fromisoformat(expected) if expected else None)

"""Date resolution on gold phrases: dateparser alone against dateparser + our rules (SPEC 11). No LLM."""

import datetime as dt
import re
import time
import warnings
from types import SimpleNamespace

from evallib import common

import dateparser

from app.services import dates, ingest

ROMAN_URDU = re.compile(
    r"\b(?:aaj|kal|parson|ke|ko|ki|agle|pichle|tak|baad|pehle|din|shaam|jald|kuch|pe|subah|raat|hafte)\b", re.I
)


def anchor_objects() -> dict[str, list]:
    return {
        key: [
            SimpleNamespace(
                name=a["name"], aliases=a["aliases"], date=dt.date.fromisoformat(a["date"]) if a["date"] else None
            )
            for a in spec["anchors"]
        ]
        for key, spec in common.personas().items()
    }


def phrases() -> list[dict]:
    found = []
    for entry in common.load("extraction"):
        for kind in ("events", "commitments", "important_dates"):
            for fact in entry["gold"][kind]:
                if not fact.get("date_phrase"):
                    continue
                if kind == "important_dates":
                    gold = f"{fact['month']:02}-{fact['day']:02}"
                    prefer = "future"
                elif kind == "commitments":
                    gold, prefer = fact["due_date"], "future"
                else:
                    gold = fact["date"]
                    prefer = ingest.event_direction(fact["modality"], entry["text"], entry["text"])
                found.append(
                    {
                        "id": fact["id"],
                        "kind": kind,
                        "phrase": fact["date_phrase"],
                        "gold": gold,
                        # a second reading accepted for a label marked ambiguous (VERIFICATION_LOG.md)
                        "also": fact.get("ambiguous", {}).get("due_date" if kind == "commitments" else "date", []),
                        "prefer": prefer,
                        "phrase_type": fact["phrase_type"],
                        "language": "roman_urdu" if ROMAN_URDU.search(fact["date_phrase"]) else "english",
                        "recorded": dt.datetime.fromisoformat(entry["recorded_at"]),
                        "persona": entry["persona"],
                    }
                )
    return found


def ours(item: dict, anchors: list) -> str | None:
    if item["kind"] == "important_dates":
        found = dates.resolve_month_day(item["phrase"], item["recorded"], item["prefer"])
        return f"{found[0]:02}-{found[1]:02}" if found else None
    day = dates.resolve(item["phrase"], item["recorded"], item["prefer"], anchors).date
    return day.isoformat() if day else None


def dateparser_only(item: dict, anchors: list) -> str | None:
    """The library as it comes, given the same clock and the same past/future hint."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        found = dateparser.parse(
            item["phrase"],
            languages=["en"],
            settings={
                "RELATIVE_BASE": item["recorded"].replace(tzinfo=None),
                "PREFER_DATES_FROM": item["prefer"],
                "DATE_ORDER": "DMY",
                "RETURN_AS_TIMEZONE_AWARE": False,
            },
        )
    if not found:
        return None
    return found.strftime("%m-%d") if item["kind"] == "important_dates" else found.date().isoformat()


def summarise(rows: list[dict]) -> dict:
    unclear = [r for r in rows if r["gold"] is None]
    clear = [r for r in rows if r["gold"] is not None]
    return {
        "n": len(rows),
        "accuracy": common.ratio(sum(r["got"] == r["gold"] for r in rows), len(rows)),
        "accuracy_resolvable": common.ratio(sum(r["got"] == r["gold"] for r in clear), len(clear)),
        "accuracy_strict": common.ratio(sum(r.get("strict_right", r["got"] == r["gold"]) for r in rows), len(rows)),
        # resolved when it should have stayed unclear: the harmful error
        "false_resolution_rate": common.ratio(sum(r["got"] is not None for r in unclear), len(unclear)),
        "should_be_unclear": len(unclear),
        "wrong_date_rate": common.ratio(sum(r["got"] not in (None, r["gold"]) for r in clear), len(clear)),
        "left_unresolved_rate": common.ratio(sum(r["got"] is None for r in clear), len(clear)),
    }


def run() -> dict:
    items, anchors = phrases(), anchor_objects()
    systems, failures = {}, []
    for system, resolve in (("dateparser_only", dateparser_only), ("ours", ours)):
        rows, spent = [], []
        for item in items:
            started = time.perf_counter()
            try:
                got, error = resolve(item, anchors[item["persona"]]), None
            except Exception as problem:
                got, error = None, type(problem).__name__
            spent.append({"latency_ms": (time.perf_counter() - started) * 1000, "cost_usd": 0.0, "error": error})
            item = {**item, "strict_right": got == item["gold"]}  # first reading only
            if got in item["also"]:
                item = {**item, "gold": got}  # the other reading of an ambiguous label: counted as right
            rows.append({**item, "got": got})
            if got != item["gold"]:
                if error:
                    kind = "crashed"
                elif item["gold"] is None:
                    kind = "false_resolution"
                elif got is None:
                    kind = f"unresolved_{item['phrase_type']}"
                else:
                    kind = f"wrong_{item['phrase_type']}"
                detail = f"{item['phrase']} (said {item['recorded']:%a %d %b}, {item['prefer']}, {item['language']})"
                failures.append(common.failure(item["id"], system, kind, item["gold"] or "unclear", got or "unclear", detail))
        systems[system] = {
            "overall": summarise(rows),
            **{
                f"by_{key}": {value: summarise([r for r in rows if r[key] == value]) for value in sorted({r[key] for r in rows})}
                for key in ("phrase_type", "language")
            },
            "performance": common.performance(spent),
        }
    return {"status": "ok", "n": len(items), "systems": systems, "failures": failures}

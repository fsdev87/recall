"""Production latency, cost and failure rate from the `calls` table (A4, D7). Read only.

    python eval/scripts/production_stats.py [--since 2026-11-20]

The deployed API and the evaluation write to the same `calls` table, and a row holds no user. A call
counts as production only when it is tied to an entry whose user is not an evaluation persona
("[test persona] ..."), which covers transcription, extraction, screenshot reading, embeddings and the
other per-entry calls. Calls with no entry (the Q&A agent, intent, query embeddings) are reported apart
as "all sources", because evaluation runs are mixed in. Only aggregates are printed: no user, entry or text.
Writes eval/results/production_<time>.json.
"""

import argparse
import datetime as dt
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from evallib import common

from sqlalchemy import select

from app.models import Call, Entry, User
from scripts import personas as test_users


def percentile(values: list[int], share: float) -> int | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(share * (len(ordered) - 1)))]


def summarise(rows: list[tuple]) -> dict:
    groups: dict[str, list[tuple]] = defaultdict(list)
    for row in rows:
        kind = row[0]
        if kind.startswith("ask:"):
            kind = ":".join(kind.split(":")[:3])  # ask:<mode>:<route>; the tool list is too fine to compare
        groups[kind].append(row)
    out = {}
    for kind, items in sorted(groups.items()):
        latencies = [r[1] for r in items if r[3]]
        costs = [r[2] for r in items if r[2] is not None]
        out[kind] = {
            "n": len(items),
            "failure_rate": round(sum(not r[3] for r in items) / len(items), 3),
            "p50_ms": percentile(latencies, 0.5),
            "p95_ms": percentile(latencies, 0.95),
            "mean_ms": round(statistics.fmean(latencies)) if latencies else None,
            "cost_usd_total": round(sum(costs), 6) if costs else None,
            "cost_usd_mean": round(statistics.fmean(costs), 8) if costs else None,
            "errors": dict(sorted({e: sum(r[4] == e for r in items) for e in {r[4] for r in items if r[4]}}.items())),
        }
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--since", default="2026-11-20", help="first day (UTC) to include")
    args = parser.parse_args()
    since = dt.datetime.fromisoformat(args.since).replace(tzinfo=dt.timezone.utc)
    db = test_users.new_session()
    try:
        columns = (Call.kind, Call.latency_ms, Call.cost_usd, Call.ok, Call.error)
        production = db.execute(
            select(*columns)
            .join(Entry, Entry.id == Call.entry_id)
            .join(User, User.id == Entry.user_id)
            .where(Call.created_at >= since, ~User.name.startswith(test_users.PREFIX))
        ).all()
        unlinked = db.execute(select(*columns).where(Call.created_at >= since, Call.entry_id.is_(None))).all()
        first_last = db.execute(select(Call.created_at).where(Call.created_at >= since).order_by(Call.created_at)).scalars().all()
    finally:
        db.rollback()
        db.close()
    result = {
        "since": args.since,
        "window": [str(first_last[0]) if first_last else None, str(first_last[-1]) if first_last else None],
        "production_entry_calls": summarise(production),
        "no_entry_calls_all_sources": summarise(unlinked),
        "note": "no_entry_calls include evaluation runs; production_entry_calls exclude evaluation personas",
    }
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = common.EVAL / "results" / f"production_{stamp}.json"
    out.write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(json.dumps(result, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())

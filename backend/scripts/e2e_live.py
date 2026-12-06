"""End-to-end check on the deployed URLs: text entry -> review -> commit -> ask -> suggestion -> approve.

    python scripts/e2e_live.py [--api URL] [--web URL]

Runs as the demo user on the deployed API. It writes one event to the test calendar, then removes it
through an approved delete suggestion and deletes the entry it created.
"""

import argparse
import datetime as dt
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx

from scripts.live_auth import sign_in
from scripts.seed import calendar_event_count, ok

API = "https://recall-api-ojmv.onrender.com"
WEB = "https://recall-six-pearl.vercel.app"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--api", default=API)
    parser.add_argument("--web", default=WEB)
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    results: list[tuple[str, bool]] = []

    def check(what: str, passed: bool, detail: str = "") -> None:
        results.append((what, passed))
        print("PASS" if passed else "FAIL", what, detail, flush=True)

    day = dt.datetime.now(dt.timezone(dt.timedelta(hours=5))).date() + dt.timedelta(days=9)
    code = f"E2E{int(time.time()) % 100000}"  # so this run finds its own entry
    text = f"I have a robotics demo rehearsal with Farida on {day.day} {day:%B %Y} at 3pm, reference {code}."

    with httpx.Client(base_url=args.api, timeout=180) as api:
        check("API /health", ok(api.get("/health")) == {"status": "ok"})
        problem = sign_in(api)
        check("signed in as the demo user (or accounts are off)", problem is None, problem or "")
        page = httpx.get(args.web, timeout=60)
        check("frontend serves", page.status_code == 200 and "Recall" in page.text)
        preflight = api.options(
            "/entries/1/commit", headers={"Origin": args.web, "Access-Control-Request-Method": "POST"}
        )
        check("CORS allows the frontend", preflight.headers.get("access-control-allow-origin") == args.web)

        before = calendar_event_count()
        started = time.perf_counter()
        entry = ok(api.post("/entries/text", json={"text": text}))
        took = time.perf_counter() - started
        entry_id = entry["id"]
        try:
            check("text entry -> review", entry["status"] == "review", f"({took:.1f}s, {entry.get('status')})")

            review = ok(api.get(f"/entries/{entry_id}/review"))
            resolved = [d["date"] for d in review["date_resolutions"]]
            check("review: date resolved by code", day.isoformat() in resolved, str(resolved))
            check("review: will suggest", bool(review["will_suggest"]))
            check("nothing in memory before commit", not any(p["display_name"] == "Farida" for p in ok(api.get("/people"))))

            committed = ok(api.post(f"/entries/{entry_id}/commit", json={}))
            check("commit", committed["status"] == "committed")

            started = time.perf_counter()
            answer = ok(api.post("/ask", json={"text": "When is my rehearsal with Farida?"}))
            took = time.perf_counter() - started
            cited = entry_id in [c["entry_id"] for c in answer["citations"]]
            check("ask: cited answer", cited and str(day.day) in answer["answer"], f"({took:.1f}s) {answer['answer']}")

            offered = [s for s in ok(api.get("/suggestions", params={"status": "suggested"})) if s["entry_id"] == entry_id]
            check("suggestion created", len(offered) == 1 and offered[0]["start_date"] == day.isoformat())
            check("inbox shows it", any(s["entry_id"] == entry_id for s in ok(api.get("/inbox"))["suggestions"]))
            if before is not None:
                check("no calendar write before approval", calendar_event_count() == before)

            if offered:
                created = ok(api.post(f"/suggestions/{offered[0]['id']}/approve"))
                check("approve -> created", created["status"] == "created")
                again = ok(api.post(f"/suggestions/{offered[0]['id']}/approve"))
                check("approving twice is one event", again["calendar_event_id"] == created["calendar_event_id"])
                if before is not None:
                    check("the event is in the test calendar", calendar_event_count() == before + 1)

                ok(api.delete(f"/entries/{entry_id}"))
                entry_id = None
                removals = [
                    s
                    for s in ok(api.get("/suggestions", params={"status": "suggested"}))
                    if s["action"] == "delete" and s["calendar_event_id"] == created["calendar_event_id"]
                ]
                check("delete entry -> delete offered", len(removals) == 1)
                for removal in removals:
                    ok(api.post(f"/suggestions/{removal['id']}/approve"))
                if before is not None:
                    check("cleanup left the calendar as it was", calendar_event_count() == before)
        finally:
            if entry_id:
                api.delete(f"/entries/{entry_id}")

    failed = [what for what, passed in results if not passed]
    print(f"{len(results) - len(failed)}/{len(results)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

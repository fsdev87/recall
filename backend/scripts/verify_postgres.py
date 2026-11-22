"""The endpoints the other live checks don't reach, on real Postgres: SQLite in the tests is more forgiving.

    python scripts/verify_postgres.py

Conflict resolution, merge, split, person edit, fact edit, entry edit, anchors, commitments and delete
everything, all as a throwaway persona. Writes nothing to the calendar.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import personas
from scripts.seed import ok

NAME = "postgres-verification"
RECORDED = "2026-11-20T10:00:00+05:00"


def steps(api):
    def remember(text: str) -> dict:
        entry = ok(api.post("/entries/text", json={"text": text, "recorded_at": RECORDED}))
        return ok(api.post(f"/entries/{entry['id']}/commit", json={}))

    def confirmed(entry: dict, section: str) -> list[dict]:
        return [fact for fact in entry[section] if fact["status"] == "confirmed"]

    first = remember("Met Saira yesterday and I will send Saira the slides by Friday. Saira's birthday is 5 March.")
    second = remember("Met Sana for lunch today. Sana's birthday is 9 March.")
    people = {p["display_name"]: p["id"] for p in ok(api.get("/people"))}

    edited = ok(api.patch(f"/people/{people['Saira']}", json={"relation": "classmate", "add_aliases": ["S"]}))
    yield "person edit", edited["relation"] == "classmate"

    ok(api.post(f"/people/{people['Saira']}/merge", json={"other_id": people["Sana"]}))
    yield "merge", len(ok(api.get("/people"))) == 1
    clashes = ok(api.get("/conflicts", params={"status": "open"}))
    yield "merge raised the birthday conflict", len(clashes) == 1
    if clashes:
        solved = ok(api.post(f"/conflicts/{clashes[0]['id']}/resolve", json={"resolution": "a"}))
        yield "conflict resolution", solved["status"] == "resolved"

    moved = [m["id"] for m in ok(api.get(f"/people/{people['Saira']}"))["mentions"] if m["entry_id"] == second["id"]]
    new = ok(api.post(f"/people/{people['Saira']}/split", json={"mention_ids": moved, "display_name": "Sana"}))
    yield "split", len(ok(api.get(f"/people/{new['id']}"))["recent_interactions"]) >= 1

    promise = confirmed(first, "commitments")[0]
    changed = ok(api.patch(f"/facts/commitment/{promise['id']}", json={"due_date": "2026-11-28"}))
    yield "fact edit", changed["version"] == 2
    yield "fact history", len(ok(api.get(f"/facts/commitment/{changed['id']}/history"))) == 2
    yield "mark done", ok(api.post(f"/commitments/{changed['id']}/done"))["state"] == "done"
    yield "commitment filter", len(ok(api.get("/commitments", params={"state": "done"}))) == 1

    reopened = ok(api.patch(f"/entries/{second['id']}", json={"raw_text": "Met Sana for dinner today."}))
    yield "entry edit", reopened["status"] == "review"
    yield "edit diff", ok(api.get(f"/entries/{second['id']}/review"))["diff"] is not None
    yield "commit after the edit", ok(api.post(f"/entries/{second['id']}/commit", json={}))["status"] == "committed"

    anchor = ok(api.get("/anchors"))[0]
    yield "anchor", ok(api.put(f"/anchors/{anchor['id']}", json={"date": "2027-03-10"}))["date"] == "2027-03-10"

    ok(api.delete(f"/entries/{second['id']}"))
    yield "entry delete", [e["id"] for e in ok(api.get("/entries"))] == [first["id"]]
    ok(api.delete("/me/data"))
    yield "delete everything", ok(api.get("/entries")) == [] and ok(api.get("/people")) == []


def main() -> int:
    sys.stdout.reconfigure(errors="replace")
    failed = 0
    with personas.new_session() as db:
        user_id = personas.create(db, NAME)
        try:
            with personas.client_as(user_id) as api:  # so DELETE /me/data can only reach this persona
                for what, passed in steps(api):
                    failed += not passed
                    print("PASS" if passed else "FAIL", what, flush=True)
        finally:
            db.rollback()
            personas.remove(db, NAME)
            print("test persona deleted")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

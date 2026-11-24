"""Live test of the flows the demo relies on but nobody had run on the deployed API (24 Nov 2026).

    python scripts/qa_live.py api        # reset the qa user, run every flow through the API, leave work for the UI
    python scripts/qa_live.py after-ui   # check what was clicked in the production frontend
    python scripts/qa_live.py cleanup    # delete the qa user and all its data

Runs against a throwaway test persona, "qa" (scripts/personas.py), never the presentation user. The deployed
API serves one user, so first point it at qa:
    python scripts/deploy_render.py deploy --demo-user-id <printed by `api`>
and afterwards back at the presentation user, then run scripts/demo_reset.py.

Flows: merge then split two people; eight birthday conflicts, four resolved here (keep A, keep B, both valid,
edit) and four left for the UI; a conversational correction ("Wednesday, not Tuesday") proposed and applied;
"I already sent Hira the notes" proposed from an entry, left for the UI to apply; a synthetic voice note
through capture, review and commit. About 25 Gemini requests on the app key and one Groq request.
"""

import argparse
import datetime as dt
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx

from scripts import personas

API = "https://recall-api-ojmv.onrender.com"
NAME = "qa"
PKT = dt.timezone(dt.timedelta(hours=5))
BIRTHDAYS = ["Sana", "Hira", "Omar", "Zara", "Nida", "Faraz", "Iqra", "Taha"]
results: list[tuple[str, bool, str]] = []


def check(name: str, passed: bool, detail: str = "") -> bool:
    results.append((name, bool(passed), detail))
    print(f"  {'ok  ' if passed else 'FAIL'} {name}{f'  ({detail})' if detail and not passed else ''}", flush=True)
    return bool(passed)


def ok(response: httpx.Response):
    if response.status_code >= 400:
        raise SystemExit(f"{response.request.method} {response.request.url.path} -> {response.status_code}: {response.text[:300]}")
    return response.json() if response.content else None


def text_entry(api: httpx.Client, text: str, days_ago: int, hour: int = 18) -> dict:
    when = (dt.datetime.now(PKT) - dt.timedelta(days=days_ago)).replace(hour=hour, minute=0, second=0, microsecond=0)
    entry = ok(api.post("/entries/text", json={"text": text, "recorded_at": when.isoformat()}))
    if entry["status"] != "review":
        raise SystemExit(f"extraction came back {entry['status']} for: {text}")
    return entry


def commit(api: httpx.Client, entry_id: int, decisions: list | None = None) -> dict:
    return ok(api.post(f"/entries/{entry_id}/commit", json={"mention_decisions": decisions or []}))


def people(api: httpx.Client, name: str) -> list[dict]:
    return [p for p in ok(api.get("/people")) if p["display_name"] == name]


def run_api(api: httpx.Client) -> None:
    print("merge and split", flush=True)
    first = text_entry(api, "Played cricket with Ali at the gym today.", 6)
    commit(api, first["id"])
    second = text_entry(api, "My cousin Ali called from Karachi today.", 5)
    review = ok(api.get(f"/entries/{second['id']}/review"))
    mention = next(m for m in review["mentions"] if m["surface_text"] == "Ali")
    check("a second Ali with a new relation is asked about, not linked (D38)", mention["resolution"] == "unresolved",
          mention["resolution"])
    commit(api, second["id"], [{"mention_id": mention["id"], "action": "new", "disambiguator": "cousin"}])
    alis = people(api, "Ali")
    check("two Alis exist", len(alis) == 2, str(alis))
    keep, other = sorted(alis, key=lambda p: p["id"])
    merged = ok(api.post(f"/people/{keep['id']}/merge", json={"other_id": other["id"]}))
    detail = ok(api.get(f"/people/{merged['id']}"))
    check("merge moves the other person's mentions", len(detail["mentions"]) == 2, str(len(detail["mentions"])))
    check("after merge one Ali is listed", len(people(api, "Ali")) == 1)
    cousin_mention = next(m for m in detail["mentions"] if m["entry_id"] == second["id"])
    split = ok(api.post(f"/people/{merged['id']}/split", json={
        "mention_ids": [cousin_mention["id"]], "display_name": "Ali", "disambiguator": "cousin"}))
    back = ok(api.get(f"/people/{split['id']}"))
    check("split makes a new person with that mention", [m["entry_id"] for m in back["mentions"]] == [second["id"]])
    check("after split two Alis again", len(people(api, "Ali")) == 2)

    print("conflicts", flush=True)
    said = " ".join(f"{name}'s birthday is on {day} {month}." for name, day, month in
                    zip(BIRTHDAYS, range(5, 13), ["March", "April", "May", "June", "July", "August", "September", "October"]))
    commit(api, text_entry(api, said, 4)["id"])
    later = "Mom corrected me today. " + " ".join(
        f"{name}'s birthday is on {day} {month}." for name, day, month in
        zip(BIRTHDAYS, range(15, 23), ["March", "April", "May", "June", "July", "August", "September", "October"]))
    commit(api, text_entry(api, later, 3)["id"])
    conflicts = ok(api.get("/conflicts", params={"status": "open"}))
    check("eight birthday conflicts detected, none resolved by code", len(conflicts) == 8, str(len(conflicts)))
    by_person = {}
    for conflict in conflicts:
        who = (conflict["fact_a"].get("person") or {}).get("display_name")
        by_person[who] = conflict
    for who, how in (("Sana", "a"), ("Hira", "b"), ("Omar", "both_valid"), ("Zara", "edited")):
        conflict = by_person[who]
        body = {"resolution": how}
        if how == "edited":
            body["edit"] = {"type": "important_date", "id": conflict["fact_a"]["id"], "changes": {"day": 30}}
        done = ok(api.post(f"/conflicts/{conflict['id']}/resolve", json=body))
        check(f"resolve {who} with {how}", done["status"] == "resolved" and done["resolution"] == how, str(done.get("resolution")))
    dates = {p["display_name"]: ok(api.get(f"/people/{p['id']}"))["important_dates"]
             for p in ok(api.get("/people")) if p["display_name"] in ("Sana", "Hira", "Omar", "Zara")}
    check("keep A leaves Sana one birthday, 5 March", [(d["month"], d["day"]) for d in dates["Sana"]] == [(3, 5)], str(dates["Sana"]))
    check("keep B leaves Hira one birthday, 16 April", [(d["month"], d["day"]) for d in dates["Hira"]] == [(4, 16)], str(dates["Hira"]))
    check("both valid keeps both of Omar's", len(dates["Omar"]) == 2, str(dates["Omar"]))
    check("edit keeps one Zara birthday on day 30", [d["day"] for d in dates["Zara"]] == [30], str(dates["Zara"]))

    print("conversational correction", flush=True)
    library = text_entry(api, "Met Bilal at the library on Tuesday to plan the project.", 2)
    commit(api, library["id"])
    answer = ok(api.post("/ask", json={"text": "That library meeting with Bilal was on Wednesday, not Tuesday"}))
    correction = answer.get("correction")
    check("the correction is proposed, not applied", answer["answer_type"] == "correction_proposed" and correction
          and correction["status"] == "proposed", answer["answer"][:120])
    if correction:
        old, new = dt.date.fromisoformat(correction["old_value"]), dt.date.fromisoformat(correction["new_value"])
        check("Tuesday becomes the Wednesday after it", old.weekday() == 1 and new == old + dt.timedelta(days=1),
              f"{old} -> {new}")
        applied = ok(api.post(f"/corrections/{correction['id']}/apply"))
        check("apply changes the fact", applied["status"] == "applied")
        history = ok(api.get(f"/facts/event/{correction['fact_id']}/history"))
        check("the old date stays in history as version 1", [v["version"] for v in history] == [1, 2]
              or sorted(v["version"] for v in history) == [1, 2], str([v["version"] for v in history]))
        again = ok(api.post(f"/corrections/{correction['id']}/apply"))
        check("applying twice changes nothing more", again["status"] == "applied"
              and len(ok(api.get(f"/facts/event/{correction['fact_id']}/history"))) == 2)

    print("'I already sent those notes'", flush=True)
    commit(api, text_entry(api, "I promised Hira I would send her the class notes by Friday.", 2, 20)["id"])
    sent = text_entry(api, "I already sent Hira the class notes.", 1)
    commit(api, sent["id"])
    proposals = ok(api.get("/inbox"))["corrections"]
    status = [c for c in proposals if c["fact_type"] == "commitment" and c["field"] == "state"]
    check("the entry proposes marking the promise done (left for the UI to apply)", len(status) == 1,
          str([(c["field"], c["new_value"]) for c in proposals]))

    print("voice note", flush=True)
    import pyttsx3

    with tempfile.TemporaryDirectory(prefix="recall-qa-", ignore_cleanup_errors=True) as folder:
        audio = Path(folder) / "note.wav"
        engine = pyttsx3.init()
        engine.setProperty("rate", 160)
        engine.save_to_file("I met Usman at the bus stop today. He will return my charger on Sunday.", str(audio))
        engine.runAndWait()
        voice = ok(api.post("/entries/voice", files={"audio": ("note.wav", audio.read_bytes(), "audio/wav")}))
    check("the voice note is transcribed and extracted", voice["status"] == "review" and "Usman" in (voice["raw_text"] or ""),
          f"{voice['status']}: {voice.get('raw_text')}")
    check("its audio can be played back", api.get(f"/entries/{voice['id']}/audio").status_code == 200)
    commit(api, voice["id"])
    owed = [c for c in ok(api.get("/dashboard"))["owed_to_me"] if "charger" in c["description"]]
    check("committed: Usman owes the charger, due on a real Sunday",
          len(owed) == 1 and owed[0]["due_date"] and dt.date.fromisoformat(owed[0]["due_date"]).weekday() == 6, str(owed))


def after_ui(api: httpx.Client) -> None:
    resolved = ok(api.get("/conflicts", params={"status": "resolved"}))
    check("all eight conflicts resolved after the UI", len(resolved) == 8 and not ok(api.get("/conflicts", params={"status": "open"})),
          str(len(resolved)))
    check("the UI used every resolution", {"a", "b", "both_valid", "edited"} <= {c["resolution"] for c in resolved
                                                                             if (c["fact_a"].get("person") or {}).get("display_name") in BIRTHDAYS[4:]})
    done = [c for c in ok(api.get("/dashboard"))["completed"] if "notes" in c["description"]]
    check("the Hira notes promise is done after Apply in the UI", len(done) == 1)
    events = [e for e in ok(api.get("/entries")) if "library" in (e["raw_text"] or "")]
    check("the library entry is still there", len(events) == 1)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("step", choices=("api", "after-ui", "cleanup"))
    parser.add_argument("--api", default=API)
    args = parser.parse_args()
    user_id = personas.persona_id(NAME)
    db = personas.new_session()
    try:
        if args.step == "cleanup":
            print("removed the qa user" if personas.remove(db, NAME) else "no qa user to remove")
            return 0
        if args.step == "api":
            personas.create(db, NAME)
    finally:
        db.close()
    with httpx.Client(base_url=args.api, timeout=240) as api:
        if ok(api.get("/entries")) and args.step == "api":
            print(f"the deployed API does not serve the empty qa user {user_id}. Point it there first:\n"
                  f"    python scripts/deploy_render.py deploy --demo-user-id {user_id}")
            return 1
        run_api(api) if args.step == "api" else after_ui(api)
    failed = [name for name, passed, _ in results if not passed]
    print(f"{len(results) - len(failed)} of {len(results)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

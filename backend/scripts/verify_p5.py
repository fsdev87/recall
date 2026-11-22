"""Live check of screenshots (SPEC P5) with a generated poster, ticket and recipe.

    pip install -r requirements-dev.txt
    python scripts/verify_p5.py

Runs as a throwaway persona. The poster's event is approved into the test calendar, then removed again
through an approved delete suggestion. Also reads each image with the OCR baseline.
"""

import datetime as dt
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from playwright.sync_api import sync_playwright

from app.config import ROOT_DIR, get_settings
from app.services import dates, vision
from scripts import personas
from scripts.seed import calendar_event_count, ok

NAME = "p5-verification"
UPLOADED = "2026-11-20T12:00:00+05:00"

IMAGES = {
    "poster": (
        "event_poster", "2026-11-28", "19:00:00", "qawwali",
        """<div style="background:#1d2545;color:#f6e7c1;height:100%;padding:34px;text-align:center;font-family:Georgia">
        <p style="letter-spacing:3px">CITY ARTS SOCIETY PRESENTS</p><h1 style="font-size:54px">Qawwali Night</h1>
        <h2>Saturday, 28th November</h2><h2>7 - 10 PM</h2><p>Open Air Theatre, F-9 Park, Islamabad</p>
        <p>Tickets Rs. 1,500 at the gate</p></div>""",
    ),
    "ticket": (
        "ticket", "2026-12-04", "08:30:00", "lahore",
        """<div style="padding:26px;font-family:Arial;border:6px dashed #333;height:100%;box-sizing:border-box">
        <h2>MARGALLA COACH &mdash; E-TICKET</h2><p>Booked on 19.11.2026</p><h1>Islamabad &rarr; Lahore</h1>
        <p><b>Travel date:</b> 04.12.2026</p><p><b>Departure:</b> 08:30 AM</p>
        <p><b>Terminal:</b> Faizabad Terminal</p><p>Seat 14A</p></div>""",
    ),
    "recipe": (
        "recipe", None, None, "karahi",
        """<div style="padding:26px;font-family:Verdana;background:#fff8ee;height:100%">
        <h1>Ammi's Chicken Karahi</h1><p>Ready in 40 minutes</p><h3>Ingredients</h3>
        <ul><li>1 kg chicken</li><li>5 tomatoes</li><li>green chillies</li></ul>
        <h3>Method</h3><p>Fry the chicken, add tomatoes and cook on high flame.</p>
        <p style="color:#888">Saved on 12 November 2026</p></div>""",
    ),
}


def render(folder: Path) -> dict[str, Path]:
    paths = {}
    with sync_playwright() as browsers:
        browser = browsers.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport={"width": 540, "height": 620})
        for name, spec in IMAGES.items():
            page.set_content(f'<html><body style="margin:0;height:100vh">{spec[-1]}</body></html>')
            paths[name] = folder / f"{name}.png"
            page.screenshot(path=str(paths[name]))
        browser.close()
    return paths


def steps(api, paths: dict[str, Path]):
    for name, (category, day, at, word, _) in IMAGES.items():
        data = {"recorded_at": UPLOADED}
        entry = ok(api.post("/entries/screenshot", files={"image": (f"{name}.png", paths[name].read_bytes())}, data=data))
        item = entry["screenshot_items"][0] if entry["screenshot_items"] else {}
        print(f"  {name}: {item.get('category')} | {item.get('title')} | {item.get('event_date')} "
              f"{item.get('event_time')} | {item.get('venue')}")
        yield f"{name}: category", item.get("category") == category
        yield f"{name}: date and time", (item.get("event_date"), item.get("event_time")) == (day, at)
        yield f"{name}: text is searchable", word in (entry["raw_text"] or "").lower()

        page = ok(api.get(f"/entries/{entry['id']}/review"))
        yield f"{name}: image beside the fields", api.get(page["image_url"]).status_code == 200
        ok(api.post(f"/entries/{entry['id']}/commit", json={}))
        offered = [s for s in ok(api.get("/suggestions")) if s["entry_id"] == entry["id"]]
        yield f"{name}: {'no ' if category == 'recipe' else ''}suggestion", bool(offered) == (category != "recipe")

        if name == "poster" and offered:
            before = calendar_event_count()
            created = ok(api.post(f"/suggestions/{offered[0]['id']}/approve"))
            yield "poster: approved event is in the calendar", (
                created["status"] == "created" and calendar_event_count() == before + 1
            )
            ok(api.delete(f"/entries/{entry['id']}"))
            removal = next(s for s in ok(api.get("/suggestions")) if s["action"] == "delete")
            ok(api.post(f"/suggestions/{removal['id']}/approve"))
            yield "poster: approved delete cleaned it up", calendar_event_count() == before

        baseline = vision.read(paths[name], engine="ocr")
        found = dates.resolve_printed(baseline.fields.date_text, dt.datetime.fromisoformat(UPLOADED))
        print(f"  {name} ({baseline.engine} + LLM): {baseline.fields.category} | {baseline.fields.title} | {found.date}")
        yield f"{name}: the OCR baseline runs", bool(baseline.text) and baseline.fields.category == category


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    settings = get_settings()
    settings.llm_cache_dir = ROOT_DIR / "eval" / ".cache"
    settings.llm_max_attempts, settings.llm_max_wait_s = 8, 60
    failed = 0
    with tempfile.TemporaryDirectory(prefix="recall-p5-", ignore_cleanup_errors=True) as folder:
        paths = render(Path(folder))
        settings.upload_dir = Path(folder) / "uploads"
        with personas.new_session() as db:
            user_id = personas.create(db, NAME)
            try:
                with personas.client_as(user_id) as api:
                    for what, passed in steps(api, paths):
                        failed += not passed
                        print("PASS" if passed else "FAIL", what, flush=True)
            finally:
                db.rollback()
                personas.remove(db, NAME)
                print("test persona deleted")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

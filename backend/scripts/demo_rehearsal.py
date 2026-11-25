"""Rehearse docs/DEMO.md automatically on the production app, record it, and screenshot every step.

    python scripts/demo_reset.py         # start from clean demo data
    python scripts/demo_rehearsal.py     # about 10 minutes; about 30 requests on the app's Gemini key
    python scripts/demo_reset.py         # the rehearsal changed the data: reset again

Uses Playwright's Chromium (already installed for the screenshot renderer). Writes, in
docs/submission/demo_backup/:
  demo_run.webm         a video of the whole run, the backup if the live demo fails
  screens/NN_step.png   one screenshot per step, for backup slides
  rehearsal.md          what each step showed, pass or fail
It clicks exactly what DEMO.md tells the presenters to click and types the same inputs.
"""

import re
import shutil
import sys
import time
from pathlib import Path

from playwright.sync_api import TimeoutError as PageTimeout
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
APP = "https://recall-six-pearl.vercel.app"
OUT = ROOT / "docs" / "submission" / "demo_backup"
SCREENS = OUT / "screens"
ANSWER_WAIT_MS = 150_000  # the free tier sometimes retries for a minute or more
results: list[tuple[str, bool, str]] = []


def shot(page, number: int, name: str) -> None:
    page.wait_for_timeout(600)
    page.screenshot(path=str(SCREENS / f"{number:02d}_{name}.png"), full_page=True)


def step(number: int, name: str, page, action) -> None:
    started = time.monotonic()
    try:
        detail = action() or ""
        results.append((f"{number:02d} {name}", True, f"{detail} ({time.monotonic() - started:.0f} s)"))
        print(f"ok   {number:02d} {name} {detail}", flush=True)
    except (PageTimeout, AssertionError, Exception) as error:  # record it and carry on with the next step
        results.append((f"{number:02d} {name}", False, f"{type(error).__name__}: {str(error)[:160]}"))
        print(f"FAIL {number:02d} {name}: {type(error).__name__}: {str(error)[:160]}", flush=True)
    shot(page, number, name)


def open_page(page, path: str, ready: str) -> None:
    page.goto(f"{APP}{path}")
    expect(page.get_by_text(ready).first).to_be_visible(timeout=90_000)


def ask(page, text: str) -> str:
    answers = page.locator("text=/route (sql|rag|both)/")
    before = answers.count()
    box = page.get_by_label("Question or correction")
    box.fill(text)
    box.press("Enter")
    expect(answers).to_have_count(before + 1, timeout=ANSWER_WAIT_MS)
    return answers.nth(before).inner_text()


def main() -> int:
    if OUT.exists():
        shutil.rmtree(SCREENS, ignore_errors=True)
    SCREENS.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")  # the installed Chrome: no browser download
        context = browser.new_context(viewport={"width": 1280, "height": 800}, record_video_dir=str(OUT / "video"),
                                      record_video_size={"width": 1280, "height": 800})
        page = context.new_page()
        page.goto(f"{APP}/health-check-warmup", wait_until="domcontentloaded")  # wakes Vercel; the API warms below

        step(1, "inbox", page, lambda: open_page(page, "/inbox", "Entries to review"))

        def which_hamza():
            page.get_by_text("Had chai with Hamza").first.click()
            expect(page.get_by_text("Who is this? Choose below")).to_be_visible(timeout=60_000)
            shot(page, 2, "hamza_cards")
            page.get_by_role("button", name=re.compile(r"Hamza \(uni\)")).first.click()
            page.get_by_role("button", name=re.compile(r"^Confirm")).click()
            expect(page.get_by_text("Saved to your memory")).to_be_visible(timeout=60_000)
            return "picked Hamza (uni), saved"
        step(3, "review_hamza_confirmed", page, which_hamza)

        def roman_urdu():
            open_page(page, "/inbox", "Entries to review")
            page.get_by_text("Kal Zainab").first.click()
            # The inbox row also shows this text, so wait for the review page itself before reading it.
            expect(page.get_by_text("Check what Recall understood")).to_be_visible(timeout=90_000)
            expect(page.get_by_role("button", name=re.compile(r"^Confirm"))).to_be_visible(timeout=60_000)
            shot(page, 4, "review_roman_urdu")
            text = page.locator("main").inner_text()
            page.get_by_role("button", name=re.compile(r"^Confirm")).click()
            expect(page.get_by_text("Saved to your memory")).to_be_visible(timeout=60_000)
            return "8 pm read: " + ("yes" if "8:00" in text or "20:00" in text or "8 pm" in text.lower() else "check")
        step(5, "review_roman_urdu_confirmed", page, roman_urdu)

        def capture():
            open_page(page, "/", "Capture a moment")
            page.get_by_role("tab", name="Type").click()
            page.get_by_label("Entry text").fill(
                "Met Bilal at Cafe Lantern today. He said he will lend me his camera next Friday.")
            page.get_by_role("button", name="Save and review").click()
            expect(page.get_by_text("Check what Recall understood")).to_be_visible(timeout=ANSWER_WAIT_MS)
            shot(page, 6, "capture_review")
            page.get_by_role("button", name=re.compile(r"^Confirm")).click()
            expect(page.get_by_text("Saved to your memory")).to_be_visible(timeout=60_000)
            return "captured, reviewed, saved"
        step(7, "capture_confirmed", page, capture)

        open_page(page, "/ask", "Ask about your life")
        for number, question in ((8, "When did I last see Hamza from uni?"),
                                 (9, "How many times did I meet Hamza from uni this month?"),
                                 (10, "What did Bilal recommend?"),
                                 (11, "What is my passport number?")):
            step(number, f"ask_{number}", page, lambda q=question: ask(page, q).strip())

        def correction():
            ask(page, "The project demo is at 4 pm, not 3 pm")
            page.get_by_role("button", name="Apply").last.click()
            expect(page.get_by_text("Correction applied").last).to_be_visible(timeout=60_000)
            return "proposed, applied"
        step(12, "correction_applied", page, correction)

        def conflict():
            open_page(page, "/conflicts", "When two entries disagree")
            sides = page.locator("div.bg-stone-50.rounded-lg")  # the A and B panels of the first conflict
            expect(sides.first).to_be_visible(timeout=60_000)
            keep = "B" if "12 Dec" in sides.nth(1).inner_text() else "A"
            shot(page, 12, "conflict_before")
            page.get_by_role("button", name=f"Keep {keep}").first.click()
            expect(page.get_by_text("No conflicts. Your entries agree.")).to_be_visible(timeout=60_000)
            return f"kept 12 December (side {keep})"
        step(13, "conflict_resolved", page, conflict)

        def reminder():
            open_page(page, "/reminders", "Calendar events Recall suggests")
            card = page.locator("div.rounded-xl", has_text="internship form").first
            card.get_by_role("button", name="Approve").click()
            # An approved reminder leaves "Waiting for you" and appears under History as "in calendar".
            expect(page.locator("div.rounded-xl", has_text="internship form")).to_have_count(0, timeout=60_000)
            page.get_by_role("tab", name=re.compile("History")).click()
            expect(page.locator("div.rounded-xl", has_text="internship form").first.get_by_text("in calendar")).to_be_visible(
                timeout=30_000)
            return "approved, written to the test calendar"
        step(14, "reminder_approved", page, reminder)

        step(15, "commitments", page, lambda: open_page(page, "/commitments", "Promises you made"))
        step(16, "people", page, lambda: open_page(page, "/people", "Everyone Recall knows"))

        def profile():
            page.get_by_text("Hamza (uni)").first.click()
            expect(page.get_by_text("Last seen")).to_be_visible(timeout=60_000)
            return page.get_by_text(re.compile(r"\d+ meetings? in the last 30 days")).first.inner_text()
        step(17, "hamza_uni_profile", page, profile)

        video = page.video.path() if page.video else None
        context.close()
        browser.close()
    if video:
        target = OUT / "demo_run.webm"
        Path(video).replace(target)
        shutil.rmtree(OUT / "video", ignore_errors=True)
        print(f"video: {target} ({target.stat().st_size / 1e6:.1f} MB)")
    lines = ["# Automated demo rehearsal", "", f"Run on {time.strftime('%Y-%m-%d %H:%M')} against {APP}, "
             "following docs/DEMO.md. Screenshots are in `screens/`, the video is `demo_run.webm`.", "",
             "| step | result | detail |", "|---|---|---|"]
    lines += [f"| {name} | {'pass' if ok else 'FAIL'} | {detail.replace('|', '/').replace(chr(10), ' ')[:200]} |"
              for name, ok, detail in results]
    (OUT / "rehearsal.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    failed = [name for name, ok, _ in results if not ok]
    print(f"{len(results) - len(failed)} of {len(results)} steps passed" + (f"; failed: {', '.join(failed)}" if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

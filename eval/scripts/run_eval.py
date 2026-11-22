"""Recall evaluation (SPEC 11).

    python eval/scripts/run_eval.py all
    python eval/scripts/run_eval.py transcription|extraction|dates|identity|qa|reminders|screenshots|corrections
    python eval/scripts/run_eval.py report      # results.md and failures CSVs again, from the saved runs
    python eval/scripts/run_eval.py interim     # labelled numbers on the fallback model, see BLOCKERS.md B2

The free tier allows 500 calls a day per model and `all` needs about 1,400. When the quota runs out it
saves what it has as incomplete. Run it again after the reset: finished work is not paid for twice.

Personas are loaded as their own users and reset before each run. Provider results are cached in
eval/.cache, so a rerun does not spend quota. Dev data is never scored.
"""

import argparse
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from evallib import common, report

from app import logs
from app.config import Settings

# Cheap and deterministic first, then in order of how much losing it to a quota would hurt.
COMPONENTS = ("dates", "identity", "extraction", "reminders", "screenshots", "qa", "corrections", "transcription")
NEEDS_MEMORY = ("identity", "qa", "corrections")


def run_component(name: str, state: dict) -> dict:
    if name == "dates":
        from evallib import dates_eval

        return dates_eval.run()
    if name == "extraction":
        from evallib import extraction

        return extraction.run()
    if name == "screenshots":
        from evallib import screenshots_eval

        return screenshots_eval.run()
    if name == "transcription":
        from evallib import transcription

        return transcription.run()

    from evallib import goldload
    from scripts import personas as test_users

    if "db" not in state:
        state["db"] = test_users.new_session()
    db = state["db"]
    db.rollback()
    if name in NEEDS_MEMORY and "memory" not in state:
        # Q&A searches by meaning, so it needs embeddings. Identity alone does not.
        state["memory"] = goldload.load_memory(db, embed=state["needs_embeddings"])
    if name == "identity":
        from evallib import identity_eval

        return identity_eval.run(state["memory"])
    if name == "reminders":
        from evallib import reminders

        return reminders.run(db)
    if name == "qa":
        from evallib import qa

        options = {"modes": state["qa_modes"], "types": state["qa_types"]} if "qa_types" in state else {}
        return qa.run(db, state["memory"], **options)
    from evallib import corrections_eval

    return corrections_eval.run(db, state["memory"])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("task", choices=[*COMPONENTS, "all", "report", "interim"])
    parser.add_argument("--keep-data", action="store_true", help="leave the eval personas in the database")
    args = parser.parse_args()
    common.setup()

    chosen = [] if args.task == "report" else list(COMPONENTS) if args.task == "all" else [args.task]
    prefix = ""
    state = {"needs_embeddings": "qa" in chosen}
    if args.task == "interim":
        from app.config import get_settings

        settings = get_settings()
        settings.gemini_model, prefix = Settings.model_fields["gemini_fallback_model"].default, "interim_"
        chosen = ["screenshots", "qa", "corrections"]
        # The judge is this model, and it must not grade itself: only the types that code can grade.
        state = {"needs_embeddings": True, "qa_modes": ("agent",),
                 "qa_types": ("exact", "temporal", "conflict", "unanswerable")}
    broken = []
    try:
        for name in chosen:
            common.say(f"== {name}")
            try:
                result = run_component(name, state)
            except common.QuotaExhausted as error:
                result = {"status": "blocked", "reason": str(error), "failures": []}
                broken.append(name)
            except Exception as error:
                print(logs.redact(traceback.format_exc()))
                result = {"status": "error", "reason": type(error).__name__, "failures": []}
                broken.append(name)
                if "db" in state:
                    state["db"].rollback()
            if name == "qa" and prefix:
                result["scope"] = "Agent only, and only question types that code grades."
            common.save(prefix + name, result)
    finally:
        if "db" in state:
            if not args.keep_data:
                from evallib import goldload

                goldload.remove_all(state["db"])
                common.say("eval personas removed")
            state["db"].close()
    report.write()
    if broken:
        common.say(f"did not finish: {', '.join(broken)}")
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())

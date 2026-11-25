"""Regrade every component from stored predictions, without a single API call (D76).

    python eval/scripts/rescore.py

Run it after fixing labels (eval/generate/ then build.py). It reads eval/predictions/ and the provider
cache in eval/.cache, regrades against the current gold, rewrites results.md and the failure CSVs, and
prints what still needs a daily run. Any request to Gemini is refused before it is sent.

It never replaces a saved result with a worse one: if a component cannot be fully regraded offline (for
example reminders on a machine without eval/.cache), its last result stays and the reason is printed.
Transcription is not regraded here: it calls Groq, so it runs in the daily run (FLEURS clips, cached).
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import run_eval
from evallib import budget, common, report


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--only", help="comma-separated components, e.g. qa,corrections (default: all but transcription)")
    args = parser.parse_args()
    chosen = set(args.only.split(",")) if args.only else set(run_eval.COMPONENTS) - {"transcription"}
    common.setup()
    budget.offline()
    state = {"needs_embeddings": False}
    kept = []
    try:
        for name in run_eval.COMPONENTS:
            if name == "transcription" or name not in chosen:
                continue
            common.say(f"== {name}")
            before = common.latest(name)
            result, _ = run_eval.attempt_component(name, state, offline=True)
            old, new = (before or {}).get("status"), result.get("status")
            if before and run_eval.RANK.get(new, 0) < run_eval.RANK.get(old, 0):
                kept.append(f"{name}: kept the {old} result from {before['file']}, offline regrading was {new}"
                            f" ({result.get('reason', '')})")
                continue
            result["rescored"] = True
            common.save(name, result)
    finally:
        if "db" in state:
            from evallib import goldload

            goldload.remove_all(state["db"])
            state["db"].close()
    report.write()
    for line in kept:
        common.say(line)
    common.say("left to do:")
    for line in run_eval.what_is_left():
        print(f"  {line}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())

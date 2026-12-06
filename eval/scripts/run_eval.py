"""Recall evaluation (SPEC 11).

    python eval/scripts/run_eval.py daily [--budget 450]   # once a day after the quota reset (resume_daily.ps1)
    python eval/scripts/run_eval.py all
    python eval/scripts/run_eval.py transcription|extraction|dates|identity|qa|reminders|screenshots|corrections
    python eval/scripts/run_eval.py report      # results.md and failures CSVs again, from the saved runs
    python eval/scripts/run_eval.py interim     # labelled numbers on the fallback model, see BLOCKERS.md B2
    python eval/scripts/rescore.py              # regrade stored predictions after label fixes, no API calls

Uses GEMINI_EVAL_API_KEY, never the app's key (D74). The free tier allows 500 requests a day per model.
The run counts its own requests per model and stops cleanly at --budget (default 450) (D77). Every
prediction is stored in eval/predictions/ apart from its score (D76), so nothing is paid for twice and a
label fix costs nothing. Dev data is never scored.

`daily` works in this order, each step resuming where the last run stopped:
  a. Q&A on the agent, then b. the sql_only and rag_only baselines, all 100 questions
  c. corrections on the shipped model
  d. any other component whose latest run is not complete
  e. with what is left, latency: agent questions answered by older code are asked again, timing only (D78)
"""

import argparse
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from evallib import budget, common, predictions, report

from app import logs
from app.config import Settings

# Cheap and deterministic first, then in order of how much losing it to a quota would hurt.
COMPONENTS = ("dates", "identity", "extraction", "reminders", "screenshots", "qa", "corrections", "transcription")
NEEDS_MEMORY = ("identity", "qa", "corrections")
RANK = {"ok": 3, "incomplete": 2, "skipped": 1, "blocked": 0, "error": 0}


def memory_loader(state: dict):
    """Gold memory, loaded at most once and only when a component must ask the system something."""

    def load():
        from evallib import goldload
        from scripts import personas as test_users

        if "db" not in state:
            state["db"] = test_users.new_session()
        if "memory" not in state:
            state["db"].rollback()
            common.say("loading gold memory")
            state["memory"] = goldload.load_memory(state["db"], embed=state.get("needs_embeddings", True))
        return state["db"], state["memory"]

    return load


def forget_memory(state: dict) -> None:
    """Corrections change the memory; latency is measured on a fresh copy."""
    if "memory" in state:
        from evallib import goldload

        goldload.remove_all(state["db"])
        del state["memory"]


def run_component(name: str, state: dict, offline: bool = False) -> dict:
    memory = memory_loader(state)
    if name == "dates":
        from evallib import dates_eval

        return dates_eval.run()
    if name == "extraction":
        from evallib import extraction

        return extraction.run(offline=offline)
    if name == "screenshots":
        from evallib import screenshots_eval

        return screenshots_eval.run(offline=offline)
    if name == "transcription":
        from evallib import transcription

        return transcription.run()
    if name == "identity":
        from evallib import identity_eval

        return identity_eval.run(memory()[1])
    if name == "reminders":
        from evallib import reminders

        if "db" not in state:  # reminders loads its own users, it only needs the session
            from scripts import personas as test_users

            state["db"] = test_users.new_session()
        state["db"].rollback()
        return reminders.run(state["db"])
    if name == "qa":
        from evallib import qa

        options = {"modes": state["qa_modes"], "types": state["qa_types"]} if "qa_types" in state else {}
        return qa.run(memory, offline=offline, **options)
    from evallib import corrections_eval

    return corrections_eval.run(memory, offline=offline)


def attempt_component(name: str, state: dict, offline: bool = False) -> tuple[dict, bool]:
    """(result, finished)."""
    try:
        result = run_component(name, state, offline)
    except common.QuotaExhausted as error:
        return {"status": "blocked", "reason": str(error), "failures": []}, False
    except Exception as error:
        print(logs.redact(traceback.format_exc()))
        if "db" in state:
            state["db"].rollback()
        return {"status": "error", "reason": type(error).__name__, "failures": []}, False
    return result, result.get("status") in ("ok", "skipped")


def latest_status(name: str) -> str:
    return (common.latest(name) or {}).get("status", "not run")


def daily_order() -> list[str]:
    rest = [name for name in COMPONENTS if name not in ("qa", "corrections") and latest_status(name) not in ("ok", "skipped")]
    return ["qa", "corrections", *rest]


def what_is_left() -> list[str]:
    """Plain lines for the end of a run: what each component still needs, and an estimate of requests."""
    lines = []
    for name in COMPONENTS:
        found = common.latest(name) or {}
        status = found.get("status", "not run")
        if name == "qa" and found.get("progress"):
            parts = []
            for mode, p in found["progress"].items():
                left = p["of"] - p["graded"]
                if left:
                    parts.append(f"{mode} {left} to go ({p['waiting_for_judge']} only need the judge)")
            lines.append(f"qa: {'; '.join(parts) or 'complete'}")
            # The agent also asks the intent classifier; the baselines go straight to the agent loop.
            agent_per = calls_per_item("qa", "agent")
            estimate = sum(p["not_predicted"] * ((calls_per_item("qa", mode) or (agent_per - 1 if mode != "agent" else agent_per))
                                                 if agent_per else 0)
                           for mode, p in found["progress"].items())
            if estimate:
                lines.append(f"    about {round(estimate)} requests to {predictions.shipped_model()} for the questions left")
        elif status != "ok":
            lines.append(f"{name}: {status}" + (f" ({found['reason']})" if found.get("reason") else ""))
    timing = predictions.Store("qa", "agent_timing").records.values()
    current = predictions.code_version()
    agent = predictions.Store("qa", "agent").records.values()
    older = sum(1 for r in agent if r["code_version"] != current)
    timed = sum(1 for r in timing if r["code_version"] == current)
    newer = sum(1 for r in agent if r["code_version"] == current)
    lines.append(f"latency on the current code: {newer + timed} of {len(agent) or 100} agent questions timed"
                 + (f", {older - timed} older answers left to re-time" if older - timed > 0 else ""))
    return lines


def calls_per_item(component: str, mode: str) -> float | None:
    records = list(predictions.Store(component, mode).records.values())
    counts = [sum(1 for c in r["used"]["calls"] if c["model"] == r["model"]) for r in records if r["prediction"]]
    return sum(counts) / len(counts) if counts else None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("task", choices=[*COMPONENTS, "all", "daily", "report", "interim"])
    parser.add_argument("--budget", type=int, default=budget.DEFAULT,
                        help="Gemini requests per model per day before stopping (the free tier allows 500)")
    parser.add_argument("--keep-data", action="store_true", help="leave the eval personas in the database")
    parser.add_argument("--latency-sample", type=int, default=0,
                        help="time latency on a fixed N-question sample instead of all 100 (D85); stays chosen")
    parser.add_argument("--a4-agent-only", action="store_true",
                        help="qa only: ask the shipped agent alone and save as qa_a4, so the complete A3 run with "
                             "its baselines stays the main Q&A result (D94)")
    args = parser.parse_args()
    common.setup()
    spend = budget.install(args.budget)
    common.say(spend.report())

    chosen = [] if args.task == "report" else list(COMPONENTS) if args.task == "all" else [args.task]
    if args.task == "daily":
        chosen = daily_order()
    prefix = ""
    state = {"needs_embeddings": any(name in ("qa", "corrections") for name in chosen)}
    if args.task == "interim":
        from app.config import get_settings

        settings = get_settings()
        settings.gemini_model, prefix = Settings.model_fields["gemini_fallback_model"].default, "interim_"
        chosen = ["screenshots", "qa", "corrections"]
        # The judge is this model, and it must not grade itself: only the types that code can grade.
        state |= {"needs_embeddings": True, "qa_modes": ("agent",),
                  "qa_types": ("exact", "temporal", "conflict", "unanswerable")}
    if args.a4_agent_only:
        if args.task != "qa":
            parser.error("--a4-agent-only works with the qa task only")
        state |= {"qa_modes": ("agent",), "qa_types": None}
        prefix = "a4_"
    broken = []
    try:
        for name in chosen:
            common.say(f"== {name}")
            result, finished = attempt_component(name, state)
            if not finished:
                broken.append(name)
            if name == "qa" and args.task == "interim":
                result["scope"] = "Agent only, and only question types that code grades."
            if args.a4_agent_only:
                result["scope"] = "A4 re-run: the shipped agent alone on the current prompt; the A3 run keeps the baselines."
            common.save(prefix + name, result)
        if args.task == "daily":
            common.say("== latency on the current code (e)")
            from evallib import qa

            if args.latency_sample and not qa.latency_sample():
                chosen_ids = qa.choose_sample(args.latency_sample)
                common.say(f"latency will be measured on a fixed {len(chosen_ids)}-question sample (latency_sample.json)")
            forget_memory(state)
            texts = qa.persona_texts({e["id"]: e for e in common.load("extraction")})
            for line in qa.retime_agent(common.load("qa"), texts, memory_loader(state)):
                common.say(line)
    finally:
        if "db" in state:
            if not args.keep_data:
                from evallib import goldload

                goldload.remove_all(state["db"])
                common.say("eval personas removed")
            state["db"].close()
    report.write()
    common.say(spend.report())
    common.say("left to do:")
    for line in what_is_left():
        print(f"  {line}", flush=True)
    if broken:
        common.say(f"did not finish: {', '.join(broken)}")
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())

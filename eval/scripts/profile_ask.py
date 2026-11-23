"""Where the time of one /ask goes, on the dev set only, with the deployed app's key (step 4 of 24 Nov).

    python eval/scripts/profile_ask.py --label after --cap 60
    python eval/scripts/profile_ask.py --label before --cap 60 --spent 29   # from a checkout of older code

Loads the dev persona as its own test user ("eval-latency-dev"), asks a few dev questions through the
same code path as /ask (conversation.respond), and prints every model and tool call with its time and
thread, the wall-clock time, and p50/p95. It counts every Gemini request and stops before --cap.

Dev data is never scored (D62); this only times it. The dev entries' embeddings are cached in
eval/.cache so a second run does not pay for them again; the questions themselves are never cached.
Reads the key and database URL from --env (default: this repo's backend/.env) and never prints them.
"""

import argparse
import datetime as dt
import json
import os
import statistics
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
QUESTIONS = ("q-dev-05", "q-dev-06", "q-dev-01", "q-dev-04")  # the first two ran clean before


def configure(env_file: Path) -> None:
    """The app's key only. The evaluation key is never exported to this process."""
    from dotenv import dotenv_values

    values = dotenv_values(env_file)
    for name in ("DATABASE_URL", "GEMINI_API_KEY", "GEMINI_MODEL", "EMBEDDING_MODEL", "APP_TIMEZONE", "DEMO_USER_ID"):
        if values.get(name):
            os.environ[name] = values[name]
    os.environ.pop("GEMINI_EVAL_API_KEY", None)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--label", required=True)
    parser.add_argument("--cap", type=int, default=60, help="Gemini requests allowed in total, both runs")
    parser.add_argument("--spent", type=int, default=0, help="requests already spent by an earlier run")
    parser.add_argument("--env", type=Path, default=ROOT / "backend" / ".env")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()

    configure(args.env)
    sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "eval" / "scripts")]
    from app import logs
    from app.config import get_settings
    from app.services import calls, conversation
    from evallib import goldload
    from scripts import personas as test_users

    logs.configure()
    settings = get_settings()
    settings.gemini_fallback_model = ""  # one model in the numbers
    log, spent = [], [args.spent]
    lock = threading.Lock()

    def observe(kind, stats, latency_ms):
        with lock:
            log.append({"kind": kind, "model": stats.model, "ms": latency_ms, "cached": bool(getattr(stats, "cached", False)),
                        "thread": threading.current_thread().name, "at": time.perf_counter()})
            if stats.model and not getattr(stats, "cached", False) and not kind.startswith("ask:"):
                spent[0] += 1

    calls.observers.append(observe)
    from app.services import retry

    slept = [0.0]
    real_sleep = time.sleep

    class Clock:  # backoff waits are the provider's, not the code's: count them, do not hide them
        perf_counter, monotonic = staticmethod(time.perf_counter), staticmethod(time.monotonic)

        @staticmethod
        def sleep(seconds):
            slept[0] += seconds
            real_sleep(seconds)

    retry.time = Clock
    calls.submit = lambda write, row: None  # nothing written to the calls table from a profiling run

    data = ROOT / "eval" / "datasets"
    spec = next(p for p in json.loads((data / "personas.json").read_text(encoding="utf-8"))["personas"] if p["key"] == "dev")
    anchors = json.loads((data / "anchors.json").read_text(encoding="utf-8"))["dev"]
    entries = [json.loads(line) for line in (data / "extraction" / "dev.jsonl").read_text(encoding="utf-8").splitlines() if line]
    questions = {q["id"]: q for q in map(json.loads, (data / "qa" / "dev.jsonl").read_text(encoding="utf-8").splitlines()) if q}

    db = test_users.new_session()
    name = goldload.user_name("dev", "latency")
    try:
        settings.llm_cache_dir = ROOT / "eval" / ".cache"  # the memory's embeddings only
        dated = [{**a, "date": dt.date.fromisoformat(a["date"]) if a["date"] else None} for a in anchors]
        persona = goldload.Persona("dev", test_users.create(db, name, dated), {**spec, "anchors": anchors})
        for entry in entries:
            goldload._remember(db, persona, entry, True)
        settings.llm_cache_dir = None  # questions are answered for real
        print(f"[{args.label}] dev memory: {len(persona.entries)} entries, requests so far {spent[0]}", flush=True)

        results = []
        for qid in QUESTIONS:
            if spent[0] + 7 > args.cap:
                print(f"[{args.label}] stopping: {spent[0]} of {args.cap} requests used", flush=True)
                break
            question = questions[qid]
            del log[:]
            db.rollback()
            slept[0] = 0.0
            started = time.perf_counter()
            reply = conversation.respond(db, persona.user_id, question["question"], "agent",
                                         dt.datetime.fromisoformat(question["asked_at"]))
            wall = (time.perf_counter() - started) * 1000
            db.rollback()
            steps = [{**c, "start_ms": round((c["at"] - started) * 1000 - c["ms"])} for c in log if not c["kind"].startswith("ask:")]
            waits = round(slept[0] * 1000)
            results.append({"id": qid, "wall_ms": round(wall), "backoff_ms": waits, "answer_type": reply["answer_type"],
                            "route": reply["route"], "sum_ms": sum(c["ms"] for c in steps), "steps": steps})
            print(f"\n[{args.label}] {qid} {question['type']}: wall {wall / 1000:.2f}s (backoff {waits / 1000:.1f}s), sum of calls "
                  f"{sum(c['ms'] for c in steps) / 1000:.2f}s, {reply['answer_type']} via {reply['route']}", flush=True)
            for c in steps:
                print(f"    {c['start_ms']:>6} ms  +{c['ms']:>5} ms  {c['kind']:<26} {c['thread']}", flush=True)

        walls = [r["wall_ms"] for r in results]
        if walls:
            ordered = sorted(walls)
            p95 = ordered[min(len(ordered) - 1, round(0.95 * (len(ordered) - 1)))]
            print(f"\n[{args.label}] n={len(walls)} wall p50 {statistics.median(walls) / 1000:.2f}s "
                  f"p95 {p95 / 1000:.2f}s; Gemini requests used in total: {spent[0]}", flush=True)
        if args.out:
            args.out.write_text(json.dumps({"label": args.label, "spent": spent[0], "results": results}, indent=1),
                                encoding="utf-8")
    finally:
        test_users.remove(db, name)
        db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

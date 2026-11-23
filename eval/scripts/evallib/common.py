"""Setup, dataset loading, measurement and result files, shared by every component."""

import datetime as dt
import hashlib
import json
import logging
import sys
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from statistics import median

EVAL = Path(__file__).resolve().parents[2]
ROOT = EVAL.parent
DATA = EVAL / "datasets"
RESULTS = EVAL / "results"
sys.path.insert(0, str(ROOT / "backend"))

from app import logs
from app.config import get_settings
from app.services import cache, calls, retry

__all__ = ["DATA", "EVAL", "RESULTS", "ROOT"]
QuotaExhausted = retry.QuotaExhausted


def setup() -> None:
    settings = get_settings()
    # Evaluation spends its own key, never the deployed app's (D74). No failover between keys.
    if not settings.gemini_eval_api_key:
        sys.exit("GEMINI_EVAL_API_KEY is not set in backend/.env: the evaluation does not use the app's key")
    settings.gemini_api_key = settings.gemini_eval_api_key
    from app.services import llm

    llm.gemini.cache_clear()
    settings.gemini_fallback_model = ""  # never mix two models in one set of numbers
    settings.llm_cache_dir = EVAL / ".cache"
    settings.llm_max_attempts, settings.llm_max_wait_s = 12, 65
    logs.configure()  # provider and driver errors quote hosts and ids, so mask them
    logging.getLogger().setLevel(logging.WARNING)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)


def say(text: str) -> None:
    print(f"{dt.datetime.now():%H:%M:%S} {text}", flush=True)


def load(dataset: str, split: str = "test") -> list[dict]:
    """Test only. The dev split is never scored."""
    if split != "test":
        raise ValueError("dev data is never scored")
    text = (DATA / dataset / f"{split}.jsonl").read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def personas() -> dict[str, dict]:
    found = json.loads((DATA / "personas.json").read_text(encoding="utf-8"))["personas"]
    anchors = json.loads((DATA / "anchors.json").read_text(encoding="utf-8"))
    return {p["key"]: {**p, "anchors": anchors[p["key"]]} for p in found if p["split"] == "test"}


# ---------- Resuming across days ----------


def row_key(component: str, *parts) -> str:
    """A graded row stays valid while the model, the code, the prompts and the gold stay the same."""
    app, digest = ROOT / "backend" / "app", hashlib.sha256()
    files = [app / "services" / f"{name}.py" for name in ("agent", "corrections", "dates", "identity", "search")]
    files += [app / "prompts" / f"{name}.md" for name in ("agent_v4", "intent_v1", "correct_v2")]
    files += [EVAL / "judge_prompt.md", DATA / "extraction" / "test.jsonl", DATA / "anchors.json"]
    for path in files:
        digest.update(path.read_bytes().replace(b"\r\n", b"\n"))
    return cache.key_of(component, get_settings().gemini_model, digest.hexdigest(), *parts)


def saved_row(key: str) -> dict | None:
    return cache.read(key)


def keep_row(key: str, row: dict) -> None:
    # Database ids change on every load, so agent prompts can't be cached. The graded row can.
    if not row.get("error"):
        cache.write(key, row)


# ---------- Measuring ----------


@dataclass
class Measured:
    """What one request spent. The same values are written to the `calls` table."""

    calls: list[dict] = field(default_factory=list)

    def _provider(self) -> list[dict]:
        return [c for c in self.calls if not c["kind"].startswith("ask:")]  # that row is the total of the others

    @property
    def latency_ms(self) -> int:
        """Provider and tool time. Backoff waits and cache reads are excluded, so a cached rerun reports the same."""
        return sum(c["latency_ms"] for c in self._provider())

    @property
    def cost_usd(self) -> float:
        return sum(c["cost_usd"] or 0 for c in self._provider())

    def summary(self) -> dict:
        return {
            "latency_ms": self.latency_ms,
            "cost_usd": self.cost_usd,
            "model_calls": sum(bool(c["model"]) for c in self._provider()),
            "calls": self.calls,
        }


@contextmanager
def measure():
    measured = Measured()

    def observe(kind, stats, latency_ms):
        measured.calls.append(
            {"kind": kind, "model": stats.model, "latency_ms": latency_ms, "cost_usd": stats.cost_usd, "ok": stats.ok}
        )

    calls.observers.append(observe)
    try:
        yield measured
    finally:
        calls.observers.remove(observe)


def percentile(values: list, q: float):
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * q
    low, high = int(position), min(int(position) + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def performance(items: list[dict], requests: int | None = None) -> dict:
    """Latency, cost and failure rate over requests. An item with `error` is a failed request."""
    worked = [item for item in items if not item.get("error")]
    latency = [item["latency_ms"] for item in worked if item.get("latency_ms") is not None]
    costs = [item["cost_usd"] for item in worked if item.get("cost_usd") is not None]
    total = requests or len(items)
    return {
        "requests": total,
        "latency_p50_ms": median(latency) if latency else None,
        "latency_p95_ms": percentile(latency, 0.95),
        "cost_per_request_usd": sum(costs) / len(costs) if costs else 0.0,
        "failure_rate": ratio(total - len(worked), total),
        "errors": dict(Counter(item["error"] for item in items if item.get("error"))),
    }


def attempt(work) -> tuple[object, dict]:
    """(result, measurement). An exhausted daily quota stops the component; anything else is a failed request."""
    with measure() as measured:
        try:
            result, error = work(), None
        except QuotaExhausted:
            raise
        except Exception as problem:
            result, error = None, type(problem).__name__  # the message could quote a key or an id
    return result, {**measured.summary(), "error": error}


# ---------- Scores ----------


def ratio(part, whole):
    return part / whole if whole else None


def prf(tp: int, fp: int, fn: int) -> dict:
    precision, recall = ratio(tp, tp + fp), ratio(tp, tp + fn)
    f1 = 2 * tp / (2 * tp + fp + fn) if (2 * tp + fp + fn) else None
    return {"tp": tp, "fp": fp, "fn": fn, "precision": precision, "recall": recall, "f1": f1}


def rate(flags) -> dict:
    values = list(flags)
    hits = sum(map(bool, values))
    return {"correct": hits, "n": len(values), "rate": ratio(hits, len(values))}


# ---------- Files ----------


def failure(item_id: str, system: str, kind: str, expected="", got="", detail="") -> dict:
    as_text = lambda value: value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    return {
        "id": item_id,
        "system": system,
        "kind": kind,
        "expected": as_text(expected),
        "got": as_text(got),
        "detail": as_text(detail),
    }


def save(component: str, result: dict) -> Path:
    RESULTS.mkdir(parents=True, exist_ok=True)
    now = dt.datetime.now(dt.timezone.utc)
    settings = get_settings()
    record = {
        "component": component,
        "created_at": now.isoformat(timespec="seconds"),
        "models": {"llm": settings.gemini_model, "embedding": settings.embedding_model},
        **result,
    }
    path = RESULTS / f"{component}_{now:%Y%m%dT%H%M%SZ}.json"
    path.write_text(
        json.dumps(record, indent=1, ensure_ascii=False, default=str) + "\n", encoding="utf-8", newline="\n"
    )
    say(f"{component}: saved {path.name}")
    return path


def latest(component: str) -> dict | None:
    """The newest run that produced numbers, else the newest skip."""
    paths = sorted(RESULTS.glob(f"{component}_[0-9]*T*Z.json"), reverse=True)
    records = [json.loads(path.read_text(encoding="utf-8")) | {"file": path.name} for path in paths]
    for wanted in (lambda r: r.get("status") == "ok", lambda r: r.get("systems")):
        if found := next((r for r in records if wanted(r)), None):
            return found
    return records[0] if records else None

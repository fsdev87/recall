"""Model predictions, stored apart from their scores (D76).

A prediction is what the system said for one item: an answer, an extraction, a screenshot reading, a
correction proposal. It is keyed by (component, mode, item id, input hash, model, prompt version) and
never by the gold labels, so fixing a label and rescoring costs no API calls. Only a change to the
item's input text, the model or a prompt makes it stale.

Each (component, mode, model) is one JSONL file in eval/predictions/, tracked in git: losing the laptop does
not lose days of free quota. Scoring reads these files and nothing else from the model.
"""

import datetime as dt
import hashlib
import json
import os
import time
from functools import lru_cache
from pathlib import Path

from evallib import common

from app.config import get_settings
from app.services.retry import QuotaExhausted

STORE = common.EVAL / "predictions"
APP = common.ROOT / "backend" / "app"
KEY_FIELDS = ("input_hash", "model", "prompt_version")


def digest(*parts) -> str:
    text = json.dumps(parts, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def file_digest(*paths: Path) -> str:
    sha = hashlib.sha256()
    for path in paths:
        sha.update(path.read_bytes().replace(b"\r\n", b"\n"))
    return sha.hexdigest()[:12]


def prompt_version(*names: str, extra=None) -> str:
    """Prompt names plus a hash of their text, so editing a prompt in place still counts as a new version."""
    paths = []
    for name in names:
        found = sorted((APP / "prompts").glob(f"{name}.*"))
        if not found:
            raise FileNotFoundError(name)
        paths += found
    tag = file_digest(*paths)
    if extra is not None:
        tag = digest(tag, extra)[:12]
    return f"{'+'.join(names)}@{tag}"


@lru_cache
def code_version() -> str:
    """The backend code the prediction ran on. Not part of the key: used to report latency per version."""
    return file_digest(*sorted(APP.rglob("*.py")), *sorted((APP / "prompts").iterdir()))


def shipped_model() -> str:
    return get_settings().gemini_model


def models_used(used: dict) -> list[str]:
    """Generation models that answered, from the call log. Embeddings and the judge are not the system."""
    embedding = get_settings().embedding_model
    return sorted({c["model"] for c in used.get("calls", []) if c.get("model") and c["model"] != embedding})


def slim(used: dict) -> dict:
    calls = [{k: c.get(k) for k in ("kind", "model", "latency_ms", "ok")} for c in used.get("calls", [])]
    kept = ("latency_ms", "cost_usd", "model_calls", "error", "latency_kind", "provider_and_tool_ms")
    return {**{k: used[k] for k in kept if k in used}, "calls": calls}


class Store:
    """One component and mode. Records are dicts with the key fields, `prediction` and `used`."""

    def __init__(self, component: str, mode: str):
        # One file per model, so a run on another model can never overwrite the shipped model's answers.
        self.component, self.mode, self.model = component, mode, shipped_model()
        self.path = STORE / f"{component}__{mode}__{self.model}.jsonl"
        self.records: dict[str, dict] = {}
        if self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    record = json.loads(line)
                    self.records[record["id"]] = record

    def get(self, item_id: str, **key) -> dict | None:
        """The stored prediction if its key still matches, else None (missing or stale)."""
        record = self.records.get(item_id)
        if record and all(record.get(field) == key[field] for field in KEY_FIELDS):
            return record
        return None

    def stale(self, item_id: str, **key) -> bool:
        return item_id in self.records and self.get(item_id, **key) is None

    def put(self, item_id: str, prediction, used: dict, **key) -> dict:
        record = {
            "id": item_id,
            **{field: key[field] for field in KEY_FIELDS},
            "models_used": models_used(used),
            "code_version": code_version(),
            "created_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            **{k: v for k, v in key.items() if k not in KEY_FIELDS},
            "prediction": prediction,
            "used": slim(used),
        }
        self.records[item_id] = record
        self._save()
        return record

    def _save(self) -> None:
        if not self.records:
            return
        STORE.mkdir(parents=True, exist_ok=True)
        lines = [json.dumps(r, ensure_ascii=False, sort_keys=True, default=str) for _, r in sorted(self.records.items())]
        partial = self.path.with_suffix(f".{os.getpid()}.tmp")
        partial.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
        for attempt in range(6):  # Windows refuses the swap while an indexer or editor has the file open
            try:
                os.replace(partial, self.path)
                return
            except PermissionError:
                if attempt == 5:
                    raise
                time.sleep(0.5 * (attempt + 1))


def on_shipped_model(record: dict) -> bool:
    """True when every generation call of the prediction was answered by the shipped model."""
    return record["model"] == shipped_model() and set(record.get("models_used") or [record["model"]]) <= {shipped_model()}


def other_models() -> dict[str, int]:
    """'component/mode on model' -> stored predictions not on the shipped model. Never in the numbers."""
    found: dict[str, int] = {}
    for path in sorted(STORE.glob("*.jsonl")) if STORE.exists() else []:
        component, mode, model = path.stem.split("__")
        if mode == "judge" or model == shipped_model():
            continue
        count = sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip())
        found[f"{component} {mode} on {model}"] = count
    return found


class Missing(QuotaExhausted):
    """A prediction is not stored and this run may not call the API (rescore). Stops like a quota."""

"""The evaluation's daily Gemini request budget (D77).

The free tier allows 500 requests a day for each model, counted from midnight Pacific time (13:00 in
Pakistan, 12:00 during US daylight time). Every real request the evaluation is about to send, retries
included, is counted per model in eval/.cache/budget.jsonl. Once a model reaches the budget (default 450),
the next request raises BudgetReached before anything is sent, and the run saves what it has.

`rescore.py` installs `offline()` instead, which refuses every request.
"""

import datetime as dt
import json
import threading
from zoneinfo import ZoneInfo

from evallib import common

from app.services import llm, retry

PATH = common.EVAL / ".cache" / "budget.jsonl"
PACIFIC = ZoneInfo("America/Los_Angeles")
DEFAULT = 450


class BudgetReached(retry.QuotaExhausted):
    def __init__(self, model: str, limit: int):
        super().__init__(f"the evaluation's daily budget of {limit} requests for {model} is used up")
        self.model = model


def quota_day() -> str:
    return dt.datetime.now(PACIFIC).date().isoformat()


class Budget:
    def __init__(self, limit: int = DEFAULT):
        self.limit = limit
        self.last_model: str | None = None
        self._lock = threading.Lock()  # the intent and embedding calls run on their own threads
        self.day, self.used = quota_day(), {}
        if PATH.exists():
            saved = json.loads(PATH.read_text(encoding="utf-8") or "{}")
            if saved.get("day") == self.day:
                self.used = saved.get("used", {})

    def _save(self) -> None:
        PATH.parent.mkdir(parents=True, exist_ok=True)
        PATH.write_text(json.dumps({"day": self.day, "used": self.used}) + "\n", encoding="utf-8")

    def check(self, model: str) -> None:
        with self._lock:
            if quota_day() != self.day:  # the quota reset while we were running
                self.day, self.used = quota_day(), {}
            self.last_model = model
            if self.used.get(model, 0) >= self.limit:
                raise BudgetReached(model, self.limit)
            self.used[model] = self.used.get(model, 0) + 1
            self._save()

    def exhausted(self, error: Exception) -> str:
        """After a quota error: which model, and remember it is gone until the reset."""
        model = getattr(error, "model", None) or self.last_model or "?"
        with self._lock:
            self.used[model] = max(self.used.get(model, 0), self.limit)
            self._save()
        return model

    def is_out(self, model: str) -> bool:
        return self.used.get(model, 0) >= self.limit

    def report(self) -> str:
        if not self.used:
            return f"no Gemini requests today ({self.day} Pacific)"
        parts = [f"{model} {count}/{self.limit}" for model, count in sorted(self.used.items())]
        return f"Gemini requests today ({self.day} Pacific): " + ", ".join(parts)


_current: Budget | None = None


def install(limit: int = DEFAULT) -> Budget:
    global _current
    _current = Budget(limit)
    llm.request_hooks[:] = [_current.check]
    return _current


def current() -> Budget | None:
    return _current


def offline() -> None:
    def refuse(model: str) -> None:
        from evallib.predictions import Missing

        raise Missing(f"rescore never calls the API, and a {model} result is not stored")

    llm.request_hooks[:] = [refuse]

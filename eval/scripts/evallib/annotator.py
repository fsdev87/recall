"""An independent AI annotator on Groq, for checking the gold labels (D83). Never Gemini.

The labels were drafted by Claude and the system under test runs on Gemini, so the annotator is a third model
family: `openai/gpt-oss-120b` on Groq. (The instruction named a Llama model; Groq no longer serves any Llama chat
model on this key, see eval/datasets/VERIFICATION_LOG.md.)

Every reply is cached on disk in eval/.cache/annotator/, keyed by model, instructions and the exact input, so a
rerun costs nothing. Groq's free tier allows 1,000 requests a day and 8,000 tokens a minute for this model: on a
429 it waits as long as the server asks and tries again.
"""

import hashlib
import json
import re
import time

import httpx

from evallib import common

from app.config import get_settings

MODEL = "openai/gpt-oss-120b"
URL = "https://api.groq.com/openai/v1/chat/completions"
CACHE = common.EVAL / ".cache" / "annotator"
spent = {"requests": 0, "cached": 0, "tokens": 0}


def _wait_for(response: httpx.Response) -> float:
    for header in ("retry-after", "x-ratelimit-reset-tokens", "x-ratelimit-reset-requests"):
        value = response.headers.get(header)
        if not value:
            continue
        try:
            return float(value)
        except ValueError:
            seconds, total = value, 0.0
            for amount, unit in re.findall(r"([\d.]+)(ms|h|m|s)", seconds):
                total += float(amount) * {"ms": 0.001, "s": 1, "m": 60, "h": 3600}[unit]
            if total:
                return total
    return 20.0


def _try_again_in(text: str) -> float | None:
    """Seconds from Groq's "Please try again in 7m12.5s" (or "41.2s"), or None."""
    match = re.search(r"try again in (?:(\d+)h)?(?:(\d+)m)?(?:([\d.]+)s)?", text)
    if not match or not any(match.groups()):
        return None
    hours, minutes, seconds = (float(part) if part else 0.0 for part in match.groups())
    return hours * 3600 + minutes * 60 + seconds


def ask(system: str, payload: dict, max_tokens: int = 4000) -> dict:
    """One JSON reply from the annotator. Cached; retried with backoff on rate limits and server errors."""
    body = {
        "model": MODEL,
        "messages": [{"role": "system", "content": system},
                     {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}],
        "response_format": {"type": "json_object"},
        "temperature": 0,
        "max_tokens": max_tokens,
        "reasoning_effort": "low",
    }
    key = hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    path = CACHE / key[:2] / f"{key}.json"
    if path.exists():
        spent["cached"] += 1
        return json.loads(path.read_text(encoding="utf-8"))["reply"]
    headers = {"Authorization": f"Bearer {get_settings().groq_api_key}"}
    for attempt in range(12):
        try:
            response = httpx.post(URL, headers=headers, json=body, timeout=180)
        except httpx.HTTPError:
            time.sleep(min(60, 5 * 2 ** attempt))
            continue
        if response.status_code == 429 or response.status_code >= 500:
            if "per day" in response.text.lower():
                # A rolling daily limit (requests or tokens). Wait if Groq says it frees up soon, else stop.
                wait = _try_again_in(response.text)
                if wait is not None and wait <= 1200:
                    time.sleep(wait + 5)
                    continue
                raise RuntimeError("Groq's daily limit for the annotator is used up: run again later "
                                   f"(cached replies are kept). Groq said: {response.text[:300]}")
            time.sleep(min(90, _wait_for(response) + 1 + attempt))
            continue
        if response.status_code >= 400:
            raise RuntimeError(f"Groq refused the request: {response.status_code} {response.text[:200]}")
        data = response.json()
        text = data["choices"][0]["message"]["content"] or "{}"
        try:
            reply = json.loads(text)
        except json.JSONDecodeError:
            body["max_tokens"] = max_tokens * 2  # a reply cut short; give it more room once
            continue
        spent["requests"] += 1
        spent["tokens"] += (data.get("usage") or {}).get("total_tokens", 0)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"model": MODEL, "reply": reply}, ensure_ascii=False), encoding="utf-8")
        return reply
    raise RuntimeError("the annotator did not answer after 12 tries")

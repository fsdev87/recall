"""Error analysis: a first-pass cause and planned fix for every failure.

Failures get the cause of their kind. REVIEWED overrides that for failures that were read one by one.
"""

import re
from collections import Counter

SHIPPED = {
    "transcription": "whisper-large-v3",
    "extraction": "few_shot",
    "dates": "ours",
    "identity": "ours",
    "qa": "agent",
    "reminders": "end_to_end",
    "screenshots": "vlm",
    "corrections": "agent",
}

# (component, kind pattern) -> (cause, planned fix). The first match wins.
RULES: list[tuple[str, str, str, str]] = []

# (component, system, id, kind) -> (cause, planned fix)
REVIEWED: dict[tuple[str, str, str, str], tuple[str, str]] = {}


def explain(component: str, failures: list[dict]) -> list[dict]:
    explained = []
    for failure in failures:
        key = (component, failure["system"], failure["id"], failure["kind"])
        if key in REVIEWED:
            cause, fix = REVIEWED[key]
        else:
            cause, fix = next(
                (
                    (rule_cause, rule_fix)
                    for name, pattern, rule_cause, rule_fix in RULES
                    if name == component and re.fullmatch(pattern, failure["kind"])
                ),
                (failure["kind"], "not analysed yet"),
            )
        explained.append({**failure, "cause": cause, "planned_fix": fix})
    return explained


def grouped(component: str, explained: list[dict]) -> list[tuple[str, int, str]]:
    ours = [f for f in explained if f["system"] == SHIPPED.get(component)]
    fixes = {f["cause"]: f["planned_fix"] for f in ours}
    return [(cause, count, fixes[cause]) for cause, count in Counter(f["cause"] for f in ours).most_common()]

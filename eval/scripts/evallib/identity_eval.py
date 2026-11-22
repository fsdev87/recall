"""Identity resolution on gold mentions: exact match only against our resolver (SPEC 11). No LLM.

Mentions arrive in time order and the simulated user corrects each one before the next, for both systems.
An outcome is one of
  correct       linked to the right person, or proposed new for someone new
  wrong_link    linked to the wrong person: an incorrect merge
  duplicate     proposed new for someone already known
  escalated     asked the user
Ambiguous = another person with that normalised name is known, or the mention is someone new who shares
a known person's name. Those should be escalated.
"""

import time
from collections import Counter, defaultdict

from evallib import common, goldload

from app.services import identity


def exact_match(mention: dict, seen: dict[str, set[str]]) -> tuple[str, str | None]:
    """The baseline: the same spelling is the same person, the first one known. It never asks."""
    surface = mention["surface"].casefold()
    known = next((key for key, surfaces in seen.items() if surface in surfaces), None)
    return ("link", known) if known else ("new_person", None)


def outcome(mention: dict, resolution: str, chosen: str | None) -> str:
    if resolution == "unresolved":
        return "escalated"
    if resolution == "new_person":
        return "duplicate" if mention["known"] else "correct"
    return "correct" if chosen == mention["gold"] else "wrong_link"


def summarise(rows: list[dict]) -> dict:
    n, counts = len(rows), Counter(r["outcome"] for r in rows)
    decided = n - counts["escalated"]
    precision, recall = common.ratio(counts["correct"], decided), common.ratio(counts["correct"], n)
    ambiguous = [r for r in rows if r["ambiguous"]]
    asked = [r for r in rows if r["outcome"] == "escalated"]
    known = [r for r in rows if r["known"]]
    return {
        "n": n,
        "outcomes": dict(counts),
        "precision": precision,
        "recall": recall,
        "f1": 2 * precision * recall / (precision + recall) if precision and recall else None,
        "incorrect_merge_rate": common.ratio(counts["wrong_link"], n),
        "duplicate_person_rate": common.ratio(counts["duplicate"], len(known)),
        "ambiguous": len(ambiguous),
        "ambiguous_escalated": common.ratio(sum(r["outcome"] == "escalated" for r in ambiguous), len(ambiguous)),
        "escalation_precision": common.ratio(sum(r["ambiguous"] for r in asked), len(asked)),
        "escalation_rate": common.ratio(len(asked), n),
        # right when it decided, or asked where asking was right
        "correct_or_rightly_asked": common.ratio(
            sum(r["outcome"] == "correct" or (r["outcome"] == "escalated" and r["ambiguous"]) for r in rows), n
        ),
    }


def run(memory: dict[str, goldload.Persona]) -> dict:
    results = {"exact_match_only": [], "ours": []}
    timings = defaultdict(list)
    for persona in memory.values():
        surfaces: dict[str, set[str]] = {}
        aliases: dict[str, set[str]] = defaultdict(set)
        for mention in persona.decisions:
            alias = identity.normalise_alias(mention["surface"])
            namesakes = {key for key in surfaces if alias in aliases[key] and key != mention["gold"]}
            base = {**mention, "ambiguous": bool(namesakes), "id": f"{mention['entry']}:{mention['surface']}"}

            started = time.perf_counter()
            resolution, chosen = exact_match(mention, surfaces)
            timings["exact_match_only"].append((time.perf_counter() - started) * 1000)
            results["exact_match_only"].append(
                {**base, "decided": resolution, "picked": chosen, "outcome": outcome(mention, resolution, chosen)}
            )

            chosen = mention["chosen"] if mention["resolution"] in ("auto", "user_confirmed") else None
            results["ours"].append(
                {**base, "decided": mention["resolution"], "picked": chosen,
                 "outcome": outcome(mention, mention["resolution"], chosen)}
            )
            surfaces.setdefault(mention["gold"], set()).add(mention["surface"].casefold())
            aliases[mention["gold"]].add(alias)

    timings["ours"] = time_resolver(memory)
    systems, failures = {}, []
    for system, rows in results.items():
        for row in rows:
            bad = row["outcome"] in ("wrong_link", "duplicate")
            needless = row["outcome"] == "escalated" and not row["ambiguous"]
            if bad or needless:
                kind = "needless_question" if needless else row["outcome"]
                detail = f"hint={row['relation_hint']}, candidates={row['candidates']}"
                failures.append(
                    common.failure(row["id"], system, kind, row["gold"], row["picked"] or row["decided"], detail)
                )
        systems[system] = {
            "overall": summarise(rows),
            "performance": common.performance([{"latency_ms": ms, "cost_usd": 0.0} for ms in timings[system]]),
            "items": rows,
        }
    return {"status": "ok", "n": len(results["ours"]), "systems": systems, "failures": failures}


def time_resolver(memory: dict) -> list[float]:
    """One decision with a full memory, database round trips included."""
    from app.db import get_sessionmaker

    timings = []
    with get_sessionmaker()() as db:
        for persona in memory.values():
            for mention in persona.decisions[:4]:
                started = time.perf_counter()
                identity.decide(db, persona.user_id, mention["surface"], mention["relation_hint"])
                timings.append((time.perf_counter() - started) * 1000)
    return timings

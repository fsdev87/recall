"""RAG retrieval quality (A4, D2): Recall@K and MRR of the search behind search_entries.

    python eval/scripts/retrieval_eval.py

Each Q&A test question with gold evidence entries is searched as written, in its persona's memory, with
three rankers built from the same two candidate lists the app uses (services/search.py): meaning only
(pgvector cosine), words only (Postgres full text) and the shipped hybrid (reciprocal rank fusion).
No date or person filter is applied, so this measures retrieval alone, not the agent's tool choice.
Questions with no gold entry (unanswerable ones) are left out. One query embedding per question, on the
evaluation key; entry embeddings come from eval/.cache. Writes eval/results/retrieval_<time>.json.
"""

import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from evallib import budget, common, goldload

from sqlalchemy import Text, cast, func, literal_column, select
from sqlalchemy.dialects.postgresql import TSQUERY

from app import logs
from app.models import Entry
from app.services import search
from app.services.embed import get_embedder
from scripts import personas as test_users

KS = (1, 3, 5, 8)
POOL = search.CANDIDATES


def rankings(db, user_id, query: str) -> dict[str, list[int]]:
    conditions = search._filters(user_id, None, None, None)
    english = literal_column("'english'")
    tsquery = cast(func.replace(cast(func.plainto_tsquery(english, query), Text), "&", "|"), TSQUERY)
    words = list(db.scalars(
        select(Entry.id).where(*conditions, Entry.tsv.bool_op("@@")(tsquery))
        .order_by(func.ts_rank(Entry.tsv, tsquery).desc(), Entry.id).limit(POOL)
    ))
    vector = get_embedder().embed_query(query)
    meaning = list(db.scalars(
        select(Entry.id).where(*conditions, Entry.embedding.is_not(None))
        .order_by(Entry.embedding.cosine_distance(vector)).limit(POOL)
    ))
    return {"vector": meaning, "keyword": words, "hybrid": search.reciprocal_rank_fusion([meaning, words])}


def scores(ranked: list[str], gold: set[str]) -> dict:
    found = {f"recall@{k}": len(gold & set(ranked[:k])) / len(gold) for k in KS}
    first = next((i for i, key in enumerate(ranked, start=1) if key in gold), None)
    return found | {"rr": 1 / first if first else 0.0}


def main() -> int:
    logs.configure()
    common.setup()
    budget.install(budget.DEFAULT)
    questions = [q for q in common.load("qa") if q.get("gold_entry_ids")]
    db = test_users.new_session()
    try:
        memory = goldload.load_memory(db, only=sorted({q["persona"] for q in questions}))
        rows = []
        for question in questions:
            persona = memory[question["persona"]]
            gold = set(question["gold_entry_ids"])
            ranked = rankings(db, persona.user_id, question["question"])
            row = {"id": question["id"], "type": question["type"], "gold": sorted(gold)}
            for name, ids in ranked.items():
                keys = [persona.entry_key.get(i, "?") for i in ids]
                row[name] = scores(keys, gold) | {"top": keys[:5]}
            rows.append(row)
            db.rollback()
    finally:
        goldload.remove_all(db)
        db.close()

    def mean(items: list[dict], ranker: str) -> dict:
        names = [f"recall@{k}" for k in KS] + ["rr"]
        out = {n: round(sum(r[ranker][n] for r in items) / len(items), 3) for n in names}
        out["mrr"] = out.pop("rr")
        return out | {"n": len(items)}

    summary = {ranker: mean(rows, ranker) for ranker in ("vector", "keyword", "hybrid")}
    by_type = {
        kind: {ranker: mean([r for r in rows if r["type"] == kind], ranker) for ranker in ("vector", "keyword", "hybrid")}
        for kind in sorted({r["type"] for r in rows})
    }
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = common.EVAL / "results" / f"retrieval_{stamp}.json"
    out.write_text(json.dumps({"status": "ok", "summary": summary, "by_type": by_type, "rows": rows}, indent=1),
                   encoding="utf-8")
    for ranker, values in summary.items():
        print(ranker, values)
    print("saved", out.relative_to(common.EVAL.parent))
    return 0


if __name__ == "__main__":
    sys.exit(main())

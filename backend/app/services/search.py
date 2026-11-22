import logging
import uuid
from collections import defaultdict

from sqlalchemy import Text, cast, func, literal_column, select
from sqlalchemy.dialects.postgresql import TSQUERY
from sqlalchemy.orm import Session

from app.models import Entry
from app.services.embed import get_embedder

log = logging.getLogger("recall.search")
CANDIDATES = 20


def reciprocal_rank_fusion(rankings: list[list[int]], k: int = 60) -> list[int]:
    scores: dict[int, float] = defaultdict(float)
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            scores[item] += 1 / (k + rank)
    return sorted(scores, key=lambda item: (-scores[item], item))


def hybrid_search(db: Session, user_id: uuid.UUID, query: str, limit: int = 8) -> list[Entry]:
    rankings: list[list[int]] = []
    try:
        vector = get_embedder().embed_query(query)
    except Exception:
        log.exception("query embedding failed, using full-text search only")
    else:
        rankings.append(
            list(
                db.scalars(
                    select(Entry.id)
                    .where(Entry.user_id == user_id, Entry.embedding.is_not(None))
                    .order_by(Entry.embedding.cosine_distance(vector))
                    .limit(CANDIDATES)
                )
            )
        )

    # plainto_tsquery ANDs every word, so a whole question would match nothing. OR them instead.
    english = literal_column("'english'")
    any_word = func.replace(cast(func.plainto_tsquery(english, query), Text), "&", "|")
    # Cast, not to_tsquery(), which would stem the stems again (university -> univers -> univer).
    tsquery = cast(any_word, TSQUERY)
    rankings.append(
        list(
            db.scalars(
                select(Entry.id)
                .where(Entry.user_id == user_id, Entry.tsv.bool_op("@@")(tsquery))
                .order_by(func.ts_rank(Entry.tsv, tsquery).desc(), Entry.id)
                .limit(CANDIDATES)
            )
        )
    )

    ids = reciprocal_rank_fusion(rankings)[:limit]
    by_id = {e.id: e for e in db.scalars(select(Entry).where(Entry.id.in_(ids), Entry.user_id == user_id))}
    return [by_id[i] for i in ids if i in by_id]

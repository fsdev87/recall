import datetime as dt
import logging
import uuid
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import Text, and_, cast, func, literal_column, or_, select
from sqlalchemy.dialects.postgresql import TSQUERY
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Commitment, Entry, Event, ImportantDate, Mention, Place, Wish, event_people
from app.services import retry
from app.services.embed import get_embedder
from app.services.facts import current

log = logging.getLogger("recall.search")
CANDIDATES = 20
# The query embedding (a provider call) is made while the full-text query runs on the database.
_EMBEDDING = ThreadPoolExecutor(max_workers=4, thread_name_prefix="embed")


def reciprocal_rank_fusion(rankings: list[list[int]], k: int = 60) -> list[int]:
    scores: dict[int, float] = defaultdict(float)
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            scores[item] += 1 / (k + rank)
    return sorted(scores, key=lambda item: (-scores[item], item))


def _filters(user_id: uuid.UUID, start: dt.date | None, end: dt.date | None, person_id: int | None) -> list:
    # Only reviewed entries are searchable (R2).
    conditions = [Entry.user_id == user_id, Entry.status == "committed"]
    if start or end:
        tz = get_settings().tz
        recorded, happened = [], [Event.entry_id == Entry.id, current(Event), Event.event_date.is_not(None)]
        if start:
            recorded.append(Entry.recorded_at >= dt.datetime.combine(start, dt.time(), tz))
            happened.append(Event.event_date >= start)
        if end:
            recorded.append(Entry.recorded_at < dt.datetime.combine(end + dt.timedelta(days=1), dt.time(), tz))
            happened.append(Event.event_date <= end)
        # In range if it was recorded then, or is about something that happened then.
        in_range = select(Event.id).where(*happened).correlate(Entry).exists()
        conditions.append(or_(and_(*recorded), in_range))
    if person_id:
        about = [
            select(Mention.entry_id).where(Mention.person_id == person_id),
            select(Event.entry_id).join(event_people).where(event_people.c.person_id == person_id, current(Event)),
            select(Commitment.entry_id).where(Commitment.counterpart_person_id == person_id, current(Commitment)),
            select(Wish.entry_id).where(Wish.person_id == person_id, current(Wish)),
            select(ImportantDate.entry_id).where(ImportantDate.person_id == person_id, current(ImportantDate)),
            select(Place.entry_id).where(Place.recommended_by_person_id == person_id, current(Place)),
        ]
        conditions.append(or_(*[Entry.id.in_(query) for query in about]))
    return conditions


def hybrid_search(
    db: Session,
    user_id: uuid.UUID,
    query: str,
    start: dt.date | None = None,
    end: dt.date | None = None,
    person_id: int | None = None,
    limit: int = 8,
) -> list[Entry]:
    conditions = _filters(user_id, start, end, person_id)
    embedding = _EMBEDDING.submit(get_embedder().embed_query, query)

    # plainto_tsquery ANDs every word, so a whole question would match nothing. OR them instead.
    english = literal_column("'english'")
    any_word = func.replace(cast(func.plainto_tsquery(english, query), Text), "&", "|")
    # Cast, not to_tsquery(), which would stem the stems again (university -> univers -> univer).
    tsquery = cast(any_word, TSQUERY)
    by_words = list(
        db.scalars(
            select(Entry.id)
            .where(*conditions, Entry.tsv.bool_op("@@")(tsquery))
            .order_by(func.ts_rank(Entry.tsv, tsquery).desc(), Entry.id)
            .limit(CANDIDATES)
        )
    )

    rankings: list[list[int]] = []
    try:
        vector = embedding.result()
    except retry.QuotaExhausted:
        if not get_settings().gemini_fallback_model:
            raise  # evaluation switches the fallback off: no quietly weaker answers there
        log.warning("embedding quota is used up, using full-text search only")
    except Exception:
        log.exception("query embedding failed, using full-text search only")
    else:
        rankings.append(
            list(
                db.scalars(
                    select(Entry.id)
                    .where(*conditions, Entry.embedding.is_not(None))
                    .order_by(Entry.embedding.cosine_distance(vector))
                    .limit(CANDIDATES)
                )
            )
        )
    rankings.append(by_words)  # same order as before: meaning first, then words

    ids = reciprocal_rank_fusion(rankings)[:limit]
    by_id = {e.id: e for e in db.scalars(select(Entry).where(Entry.id.in_(ids), Entry.user_id == user_id))}
    return [by_id[i] for i in ids if i in by_id]

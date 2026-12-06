import datetime as dt

from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.deps import DB, UserId
from app.models import Commitment, ImportantDate, Person, Place, Wish
from app.schemas import MergeIn, PersonDetail, PersonEditIn, PersonOut, SplitIn
from app.services import dates, history as person_history, people as people_service
from app.services.facts import current

router = APIRouter(prefix="/people", tags=["people"])


def _summary(person: Person) -> dict:
    return {
        "id": person.id,
        "display_name": person.display_name,
        "disambiguator": person.disambiguator,
        "relation": person.relation,
        "notes": person.notes,
        "aliases": sorted({alias.alias_normalised for alias in person.aliases}),
    }


@router.get("", response_model=list[PersonOut])
def list_people(db: DB, user_id: UserId):
    rows = db.scalars(
        select(Person)
        .where(Person.user_id == user_id, Person.merged_into_id.is_(None))
        .options(selectinload(Person.aliases))
        .order_by(Person.display_name, Person.id)
    )
    return [_summary(person) for person in rows]


@router.get("/{person_id}", response_model=PersonDetail)
def get_person(db: DB, user_id: UserId, person_id: int):
    today = dates.today()
    person = db.scalar(
        select(Person).where(Person.id == person_id, Person.user_id == user_id, Person.merged_into_id.is_(None))
    )
    if not person:
        raise HTTPException(404, "Person not found")

    def current_rows(model, column, *extra):
        return db.scalars(select(model).where(column == person_id, current(model), *extra)).all()

    history = person_history.happened(db, user_id, person_id, today)
    month_ago = today - dt.timedelta(days=30)
    return {
        **_summary(person),
        "last_seen": next(
            (
                {"date": day, "entry_id": event.entry_id, "date_is_recording_day": estimated}
                for event, day, estimated in history
                if day
            ),
            None,
        ),
        "meetings_last_30_days": [
            event for event, day, _ in history if event.event_type == "meeting" and day and day >= month_ago
        ],
        "important_dates": current_rows(ImportantDate, ImportantDate.person_id),
        "wishes": current_rows(Wish, Wish.person_id),
        "open_commitments": current_rows(
            Commitment, Commitment.counterpart_person_id, Commitment.state == "open"
        ),
        "recommended_places": current_rows(Place, Place.recommended_by_person_id),
        "recent_interactions": [event for event, _, _ in history[:10]],
        "mentions": person_history.mentions(db, user_id, person_id),
        "overview": person_history.overview(db, user_id, person_id, today, history),
    }


@router.patch("/{person_id}", response_model=PersonOut)
def edit_person(db: DB, user_id: UserId, person_id: int, body: PersonEditIn):
    person = people_service.edit(db, user_id, person_id, body)
    db.commit()
    return _summary(person)


@router.post("/{person_id}/merge", response_model=PersonOut)
def merge_people(db: DB, user_id: UserId, person_id: int, body: MergeIn):
    person = people_service.merge(db, user_id, person_id, body.other_id)
    db.commit()
    return _summary(person)


@router.post("/{person_id}/split", response_model=PersonOut)
def split_person(db: DB, user_id: UserId, person_id: int, body: SplitIn):
    person = people_service.split(db, user_id, person_id, body)
    db.commit()
    return _summary(person)

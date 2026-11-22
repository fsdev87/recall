import datetime as dt
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.config import get_settings
from app.db import get_db
from app.models import Commitment, ImportantDate, Person, Place, Wish
from app.routers.stub import NOT_BUILT, not_built
from app.schemas import PersonDetail, PersonOut
from app.services import agent, dates
from app.services.facts import current

router = APIRouter(prefix="/people", tags=["people"])
DB = Annotated[Session, Depends(get_db)]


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
def list_people(db: DB):
    rows = db.scalars(
        select(Person)
        .where(Person.user_id == get_settings().demo_user_id, Person.merged_into_id.is_(None))
        .options(selectinload(Person.aliases))
        .order_by(Person.display_name, Person.id)
    )
    return [_summary(person) for person in rows]


@router.get("/{person_id}", response_model=PersonDetail)
def get_person(db: DB, person_id: int):
    user_id, today = get_settings().demo_user_id, dates.today()
    person = db.scalar(
        select(Person).where(Person.id == person_id, Person.user_id == user_id, Person.merged_into_id.is_(None))
    )
    if not person:
        raise HTTPException(404, "Person not found")

    def current_rows(model, column, *extra):
        return db.scalars(select(model).where(column == person_id, current(model), *extra)).all()

    history = agent.happened(db, user_id, person_id, today)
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
    }


@router.patch("/{person_id}", responses=NOT_BUILT)
def edit_person(person_id: int):
    raise not_built("P3")


@router.post("/{person_id}/merge", responses=NOT_BUILT)
def merge_people(person_id: int):
    raise not_built("P2")


@router.post("/{person_id}/split", responses=NOT_BUILT)
def split_person(person_id: int):
    raise not_built("P2")

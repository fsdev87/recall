from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.config import get_settings
from app.db import get_db
from app.models import Birthday, Event, Person, Place, Promise, Wish, event_people
from app.schemas import PersonDetail, PersonOut
from app.services.agent import last_seen

router = APIRouter(prefix="/people", tags=["people"])
DB = Annotated[Session, Depends(get_db)]


def _summary(person: Person) -> dict:
    return {
        "id": person.id,
        "canonical_name": person.canonical_name,
        "aliases": [a.alias_normalised for a in person.aliases],
    }


@router.get("", response_model=list[PersonOut])
def list_people(db: DB):
    rows = db.scalars(
        select(Person)
        .where(Person.user_id == get_settings().demo_user_id)
        .options(selectinload(Person.aliases))
        .order_by(Person.canonical_name)
    )
    return [_summary(person) for person in rows]


@router.get("/{person_id}", response_model=PersonDetail)
def get_person(db: DB, person_id: int):
    user_id = get_settings().demo_user_id
    person = db.scalar(select(Person).where(Person.id == person_id, Person.user_id == user_id))
    if not person:
        raise HTTPException(404, "Person not found")
    seen = last_seen(db, user_id, person.aliases[0].alias_normalised) if person.aliases else {}
    return {
        **_summary(person),
        "last_seen": seen.get("date"),
        "birthday": db.scalar(select(Birthday).where(Birthday.person_id == person_id)),
        "events": db.scalars(
            select(Event)
            .join(event_people)
            .where(event_people.c.person_id == person_id)
            .order_by(Event.event_date.desc().nulls_last(), Event.id.desc())
        ).all(),
        "promises": db.scalars(select(Promise).where(Promise.to_person_id == person_id)).all(),
        "wishes": db.scalars(select(Wish).where(Wish.person_id == person_id)).all(),
        "recommended_places": db.scalars(select(Place).where(Place.recommended_by_person_id == person_id)).all(),
    }

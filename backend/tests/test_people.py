import uuid

import pytest
from sqlalchemy import func, select

from app.models import Person, PersonAlias, User, Wish
from app.services import people


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("Ali", "ali"),
        ("ALI", "ali"),
        ("  Ali   Raza ", "ali raza"),
        ("Ali bhai", "ali"),
        ("Ali-bhai", "ali"),
        ("Bilal Bhaiya", "bilal"),
        ("Ayesha baji", "ayesha"),
        ("Sana Api", "sana"),
        ("Khan Sahab", "khan"),
        ("Sir Ahmed", "ahmed"),
        ("Uncle Tariq", "tariq"),
        ("Nasreen Aunty", "nasreen"),
        ("Dr. Hamza", "dr hamza"),
        ("Ali's", "ali"),
        ("Ali’s", "ali"),
        ("Sa'ad", "saad"),
        ("Bhaiya", "bhaiya"),
        ("Uncle", "uncle"),
        ("Sirraj", "sirraj"),
        ("Apinder", "apinder"),
        ("عَلی", "عَلی"),
        ("राहुल", "राहुल"),
        ("", ""),
        ("...", ""),
    ],
)
def test_normalise_alias(raw, expected):
    assert people.normalise_alias(raw) == expected


def test_display_name_keeps_case_and_drops_honorifics():
    assert people.display_name("Ali Raza bhai") == "Ali Raza"


def test_creates_person_and_alias(db, user_id):
    person = people.resolve_person(db, user_id, "Ali bhai")
    assert person.canonical_name == "Ali"
    assert [a.alias_normalised for a in person.aliases] == ["ali"]


@pytest.mark.parametrize("variant", ["ali", "ALI", "Ali bhai", "Ali sahab", "Ali's", " Ali "])
def test_variants_resolve_to_the_same_person(db, user_id, variant):
    original = people.resolve_person(db, user_id, "Ali")
    assert people.resolve_person(db, user_id, variant).id == original.id
    assert db.scalar(select(func.count(Person.id))) == 1


@pytest.mark.parametrize("other", ["Aly", "Ali Raza", "Alina"])
def test_matching_is_exact_not_fuzzy(db, user_id, other):
    original = people.resolve_person(db, user_id, "Ali")
    assert people.resolve_person(db, user_id, other).id != original.id


def test_manual_alias_is_honoured(db, user_id):
    person = people.resolve_person(db, user_id, "Muhammad Hamza")
    db.add(PersonAlias(user_id=user_id, person_id=person.id, alias_normalised="hamza"))
    db.flush()
    assert people.resolve_person(db, user_id, "Hamza bhai").id == person.id


@pytest.mark.parametrize("name", [None, "", "  ", "...", "I", "me", "she", "Someone"])
def test_non_names_do_not_create_people(db, user_id, name):
    assert people.resolve_person(db, user_id, name) is None
    assert db.scalar(select(func.count(Person.id))) == 0


def test_find_person_never_creates(db, user_id):
    assert people.find_person(db, user_id, "Ghost") is None
    assert db.scalar(select(func.count(Person.id))) == 0


def test_aliases_are_scoped_to_the_user(db, user_id):
    other = User(id=uuid.uuid4(), name="Other")
    db.add(other)
    db.flush()
    mine = people.resolve_person(db, user_id, "Ali")
    theirs = people.resolve_person(db, other.id, "Ali")
    assert mine.id != theirs.id


def test_orphans_are_removed_but_referenced_people_stay(db, user_id, make_entry):
    deleted, kept = make_entry("Met Ali, Sara and Omar."), make_entry("A note about Omar.")
    people.resolve_person(db, user_id, "Ali")
    people.resolve_person(db, user_id, "Omar")
    sara = people.resolve_person(db, user_id, "Sara")
    db.add(Wish(user_id=user_id, entry_id=kept.id, source_span="x", person_id=sara.id, item="book"))
    db.flush()
    transcript = deleted.transcript
    db.delete(deleted)
    db.flush()

    people.delete_orphans(db, user_id, transcript)
    db.flush()

    assert set(db.scalars(select(Person.canonical_name))) == {"Sara", "Omar"}

import uuid

import pytest
from sqlalchemy import func, select

from app.models import Mention, Person, PersonAlias, User, Wish
from app.services import identity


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
        ("Sana apa", "sana"),
        ("Khan Sahab", "khan"),
        ("Khan sb.", "khan"),
        ("Sir Ahmed", "ahmed"),
        ("Madam Nida", "nida"),
        ("Uncle Tariq", "tariq"),
        ("Nasreen Aunty", "nasreen"),
        ("Rubina khala", "rubina"),
        ("Asif mamu", "asif"),
        ("Chacha Karim", "karim"),
        ("Hamzah", "hamza"),
        ("Sarah", "sara"),
        ("Shah", "shah"),
        ("Noah", "noah"),
        ("Dr. Hamza", "dr hamza"),
        ("Ali's", "ali"),
        ("Ali’s", "ali"),
        ("Sa'ad", "saad"),
        ("Bhaiya", "bhaiya"),
        ("Mamu", "mamu"),
        ("Sirraj", "sirraj"),
        ("Apinder", "apinder"),
        ("عَلی", "عَلی"),
        ("राहुल", "राहुल"),
        ("", ""),
        ("...", ""),
    ],
)
def test_normalise_alias(raw, expected):
    assert identity.normalise_alias(raw) == expected


def test_display_name_keeps_case_and_drops_honorifics():
    assert identity.display_name("Ali Raza bhai") == "Ali Raza"


@pytest.mark.parametrize("variant", ["ali", "ALI", "Ali bhai", "Ali sahab", "Ali's", " Ali "])
def test_variants_link_to_the_one_exact_candidate(db, user_id, make_person, variant):
    ali = make_person("Ali")
    decision = identity.decide(db, user_id, variant)
    assert (decision.resolution, decision.person_id) == ("auto", ali.id)


@pytest.mark.parametrize("other", ["Aly", "Ali Raza", "Alina", "Ghost"])
def test_unknown_names_propose_a_new_person_without_creating_one(db, user_id, make_person, other):
    make_person("Ali")
    decision = identity.decide(db, user_id, other)
    assert (decision.resolution, decision.person_id) == ("new_person", None)
    assert db.scalar(select(func.count(Person.id))) == 1


def test_same_name_people_are_never_picked_automatically(db, user_id, make_person):
    make_person("Hamza", "uni", "classmate")
    make_person("Hamza", "cousin", "cousin")
    decision = identity.decide(db, user_id, "Hamza", "my cousin")
    assert (decision.resolution, decision.person_id) == ("unresolved", None)
    assert decision.candidates[0].disambiguator == "cousin"  # ranked first, still the user's choice


def test_contradicting_relation_is_unresolved(db, user_id, make_person):
    make_person("Hamza", relation="classmate")
    assert identity.decide(db, user_id, "Hamza", "cousin").resolution == "unresolved"


@pytest.mark.parametrize("stated", [None, "my classmate", "classmate from uni"])
def test_matching_or_absent_relation_links(db, user_id, make_person, stated):
    hamza = make_person("Hamza", relation="classmate")
    assert identity.decide(db, user_id, "Hamza", stated).person_id == hamza.id


def test_fuzzy_match_is_a_candidate_but_never_linked(db, user_id, make_person):
    make_person("Muhammad")
    decision = identity.decide(db, user_id, "Muhamad")
    assert (decision.resolution, decision.person_id) == ("unresolved", None)
    assert [c.match for c in decision.candidates] == ["fuzzy"]


@pytest.mark.parametrize("source, expected", [("extraction", "new_person"), ("user", "auto")])
def test_initials_match_only_aliases_the_user_registered(db, user_id, make_person, source, expected):
    make_person("H", source=source)
    assert identity.decide(db, user_id, "H").resolution == expected


def test_manual_alias_is_honoured(db, user_id, make_person):
    person = make_person("Muhammad Hamza")
    db.add(PersonAlias(user_id=user_id, person_id=person.id, alias_normalised="hamza", source="user"))
    db.flush()
    assert identity.decide(db, user_id, "Hamza bhai").person_id == person.id


def test_merged_people_are_not_candidates(db, user_id, make_person):
    kept, merged = make_person("Ali"), make_person("Ali")
    merged.merged_into_id = kept.id
    db.commit()
    assert identity.decide(db, user_id, "Ali").person_id == kept.id


def test_aliases_are_scoped_to_the_user(db, make_person):
    make_person("Ali")
    other = User(id=uuid.uuid4(), name="Other")
    db.add(other)
    db.flush()
    assert identity.decide(db, other.id, "Ali").resolution == "new_person"


@pytest.mark.parametrize("name", [None, "", "  ", "...", "I", "me", "she", "Someone"])
def test_non_names(name):
    assert not identity.is_name(name)


def test_question_names(db, user_id, make_person):
    uni = make_person("Hamza", "uni")
    make_person("Hamza", "cousin")
    assert len(identity.resolve_question_name(db, user_id, "Hamza")) == 2
    labelled = identity.resolve_question_name(db, user_id, "Hamza (uni)")
    assert [c.person_id for c in labelled] == [uni.id]
    in_question = identity.resolve_question_name(db, user_id, "Hamza", "When did I see Hamza from uni?")
    assert [c.person_id for c in in_question] == [uni.id]


def test_only_unreferenced_people_without_notes_are_removed(db, user_id, make_entry, make_person):
    gone, referenced, noted = make_person("Ali"), make_person("Sara"), make_person("Omar", notes="met at uni")
    entry = make_entry("note")
    db.add(Wish(user_id=user_id, entry_id=entry.id, source_span="x", person_id=referenced.id, item="book"))
    db.flush()

    identity.delete_unreferenced_people(db, {gone.id, referenced.id, noted.id})
    db.flush()

    assert set(db.scalars(select(Person.display_name))) == {"Sara", "Omar"}


@pytest.mark.parametrize("stated", ["cousin", "my chemistry teacher", "neighbour"])
def test_a_new_relation_for_a_known_name_is_asked_about(db, user_id, make_person, stated):
    make_person("Hamza")  # nothing says this Hamza is the cousin
    assert identity.decide(db, user_id, "Hamza", stated).resolution == "unresolved"


@pytest.mark.parametrize("stated", ["friend", "my friend", "yaar"])
def test_vague_relations_do_not_interrupt(db, user_id, make_person, stated):
    hamza = make_person("Hamza", relation="classmate")
    assert identity.decide(db, user_id, "Hamza", stated).person_id == hamza.id


@pytest.mark.parametrize("stated", ["uni", "from my class", "batchmate"])
def test_synonymous_relations_link(db, user_id, make_person, stated):
    hamza = make_person("Hamza", relation="classmate")
    assert identity.decide(db, user_id, "Hamza", stated).person_id == hamza.id


def test_an_honorific_ranks_but_never_links(db, user_id, make_person):
    make_person("Hamza", "cousin")
    bhai = make_person("Hamza bhai")
    decision = identity.decide(db, user_id, "Hamza bhai")
    assert (decision.resolution, decision.person_id) == ("unresolved", None)
    assert decision.candidates[0].person_id == bhai.id


def test_shared_company_ranks_but_never_links(db, user_id, make_entry, make_person):
    cousin, uni, ali = make_person("Hamza", "cousin"), make_person("Hamza", "uni"), make_person("Ali")
    entry = make_entry("lab with Hamza and Ali")
    for person, surface in ((uni, "Hamza"), (ali, "Ali")):
        db.add(Mention(user_id=user_id, entry_id=entry.id, surface_text=surface, source_span=surface,
                       person_id=person.id, resolution="auto", candidates={}))
    db.commit()
    decision = identity.decide(db, user_id, "Hamza", context=identity.Context(frozenset({"hamza", "ali"})))
    assert decision.resolution == "unresolved"
    assert [c.person_id for c in decision.candidates] == [uni.id, cousin.id]


def test_a_question_can_pick_by_honorific(db, user_id, make_person):
    bhai = make_person("Hamza bhai")
    make_person("Hamza", "cousin")
    ask = lambda name, question: identity.resolve_question_name(db, user_id, name, question)
    assert [c.person_id for c in ask("Hamza bhai", "When did I last see Hamza bhai?")] == [bhai.id]
    assert [c.person_id for c in ask("Hamza", "When did I last see Hamza bhai?")] == [bhai.id]
    assert len(ask("Hamza", "When did I last see Hamza?")) == 2


def test_a_person_merged_into_a_deleted_person_goes_with_them(db, make_person):
    kept, absorbed = make_person("Ali"), make_person("Aly")
    absorbed.merged_into_id = kept.id
    db.commit()
    identity.delete_unreferenced_people(db, {kept.id})
    db.flush()
    assert db.scalar(select(func.count(Person.id))) == 0

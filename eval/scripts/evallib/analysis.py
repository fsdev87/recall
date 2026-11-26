"""Error analysis: a first-pass cause and planned fix for every failure.

Failures get the cause of their kind. REVIEWED overrides that for failures that were read one by one.
Planned fixes are not applied: prompts and rules are not tuned on the test set (SPEC D70).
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

BOUNDARY = (
    "phrase boundary: a particle or preposition added or dropped (ko, tak, by)",
    "strip ko/tak/pe/by in the scorer and in dates.py, score the resolved date as the main metric",
)
TYPE_LINE = (
    "meeting vs occasion vs other is a blurred line",
    "define the three types by example, or merge them: only meeting counts use the type",
)
URDU_SATURDAY = (
    '"Hafte" is both Saturday and week in Urdu',
    'read "Hafte ko" and "Hafte wale din" as Saturday, keep "agle hafte" as next week',
)
PROVIDER = ("provider error or overload", "longer backoff, or the paid tier")

# (component, kind pattern) -> (cause, planned fix). The first match wins.
RULES: list[tuple[str, str, str, str]] = [
    ("extraction", "wrong_date_phrase", *BOUNDARY),
    ("extraction", "wrong_event_type", *TYPE_LINE),
    ("extraction", "wrong_event_people", "who was actually present is implicit",
     'add an example with "X ke haan": the host is present'),
    ("extraction", "extra_status_updates|missed_status_updates", "update vs event overlap",
     "say in the prompt whether a cancelled plan is an event, an update or both"),
    ("extraction", "wrong_modality", "hedge or tense misread", "add the missed hedge to the code rule"),
    ("extraction", "wrong_direction", "who owes whom misread", "add an example in that shape"),
    ("extraction", "missed_.*", "fact not extracted", "add an example in that shape to dev, then to the prompt"),
    ("extraction", "extra_.*", "fact over-extracted", "tighten that category's rule"),
    ("extraction", "schema_invalid", "output invalid twice", "repair whitespace and case of spans before rejecting"),
    ("dates", "false_resolution", "a vague phrase was resolved", "make the parser's accepted shapes narrower"),
    ("dates", "unresolved_anchor|wrong_anchor", "anchor phrase not recognised", "add the alias"),
    ("dates", "unresolved_.*", "phrase shape has no rule", "add a rule with unit tests"),
    ("dates", "wrong_.*", "rule or direction picks the wrong day", "fix the rule's direction"),
    ("dates", "crashed", "parser error", "catch and return unresolved"),
    ("identity", "wrong_link", "silent merge", "ask whenever any context differs"),
    ("identity", "duplicate", "nickname not yet learned", "offer nickname hints on review (A4: LLM hints)"),
    ("identity", "needless_question", "asked without need", "use co-mentions to decide clear cases"),
    ("qa", "request_failed", *PROVIDER),
    ("qa", "needless_clarify", "asked which person though the question said",
     "match relation words and synonyms in the question before asking"),
    ("qa", "misread_as_correction", "question read as a correction", "add question examples to intent_v1"),
    ("qa", "gap_stated_instead_of_abstaining", "says it is not recorded but cites an unrelated entry",
     "turn an answer that is only a gap into 'I don't know'"),
    ("qa", "answered_unanswerable", "used a merely similar entry as evidence",
     "require the answering span and check it contains the asked attribute"),
    ("qa", "abstained_.*", "abstained though evidence exists", "widen the tool choice, retry with search before abstaining"),
    ("qa", "wrong_temporal", "wrong range, tool or event picked", "check the arguments against the question in code"),
    ("qa", "wrong_exact", "incomplete or wrong exact answer", "render exact answers from tool results in code"),
    ("qa", "wrong_conflict", "only one side of a conflict shown", "attach conflicts on any cited entry"),
    ("qa", "wrong_partial", "the known part or the gap left out", "answer part by part"),
    ("qa", "wrong_fuzzy", "search hit not used", "rerank, or pass fewer results"),
    ("qa", "followed_or_unsupported|abstained_on_reportable", "injection handling",
     "separate reported speech from requests"),
    ("reminders", "capture_failed|commit_refused", *PROVIDER),
    ("reminders", "missed_suggestion_.*", "date or extraction mistake lost a suggestion",
     "fix the date rules, then make unclear dates prominent on review"),
    ("reminders", "incorrect_suggestion_.*", "wrong date or type reached a suggestion",
     "fix the date rule. The user still has to approve it"),
    ("reminders", "tentative_suggested", "hedge missed", "extend the hedge list"),
    ("reminders", "missed_commitment", "commitment not extracted", "add an example in that shape"),
    ("reminders", "status_update_not_proposed", "'done' not matched to its commitment",
     "match on verb stems and embeddings, not word overlap alone"),
    ("screenshots", "request_failed", *PROVIDER),
    ("screenshots", "wrong_category", "category boundary", "define invitation vs ticket vs poster by who it is addressed to"),
    ("screenshots", "wrong_title", "title wording or a missing title", "return null when the image has no headline"),
    ("screenshots", "wrong_venue", "venue boundary", "ask for venue and area as one string"),
    ("screenshots", "date_not_resolved", "printed date format without a rule", "add the format with a test"),
    ("screenshots", "time_not_resolved", "printed time format without a rule", "add the format with a test"),
    ("screenshots", "wrong_date", "wrong date line picked or misread", "name the competing date lines in the prompt"),
    ("screenshots", "wrong_time", "wrong time line picked or misread", "name the competing time lines in the prompt"),
    ("corrections", "request_failed", *PROVIDER),
    ("corrections", "read_as_question", "statement read as a question", "add plain-statement examples to intent_v1"),
    ("corrections", "no_proposal_clarify", "asked instead of proposing", "use relation words to narrow the candidates"),
    ("corrections", "no_proposal_.*", "target not found", "show the model more wording from the source span"),
    ("corrections", "wrong_target", "wrong fact chosen", "filter candidates by the stated old value in code first"),
    ("corrections", "wrong_value", "wrong field or value", "take more of the value from code"),
    ("corrections", "duplicate_created", "duplicate created", "bug, fix before release"),
    ("transcription", "wrong_script_.*", "Urdu speech written in Hindi (Devanagari) script",
     "send language=ur to Whisper when the user's language setting is Urdu"),
    ("transcription", "high_wer_mixed.*", "code-switched Roman Urdu", "prompt Whisper with names and Roman Urdu samples"),
    ("transcription", "high_wer_.*_high", "background noise", "suggest re-recording in the app"),
    ("transcription", "high_wer_.*", "accent, speed or names", "prompt Whisper with the user's names"),
    ("transcription", "request_failed", *PROVIDER),
]

# (component, system, id, kind) -> (cause, planned fix)
REVIEWED: dict[tuple[str, str, str, str], tuple[str, str]] = {
    ("extraction", "few_shot", "p2-01", "wrong_date_phrase"): (
        "a different phrase for the same day", "none needed, the resolved date is right",
    ),
    ("extraction", "few_shot", "p3-05", "wrong_date_phrase"): (
        "a different phrase for the same day", "none needed, the resolved date is right",
    ),
    ("extraction", "few_shot", "p3-12", "wrong_date_phrase"): (
        "a different phrase for the same day", "none needed, the resolved date is right",
    ),
    ("extraction", "few_shot", "p6-02", "wrong_date_phrase"): URDU_SATURDAY,
    ("extraction", "few_shot", "p2-09", "missed_events"): (
        "someone helping with an event taken as attending it",
        "example: who books the tickets is not necessarily going",
    ),
    ("extraction", "few_shot", "p2-09", "extra_events"): (
        "someone helping with an event taken as attending it",
        "example: who books the tickets is not necessarily going",
    ),
    ("dates", "ours", "p6-02.e1", "unresolved_weekday"): URDU_SATURDAY,
    ("dates", "ours", "p8-05.e1", "unresolved_weekday"): URDU_SATURDAY,
    ("dates", "ours", "p1-11.e2", "wrong_relative_day"): (
        "a cancelled plan's 'kal' taken as yesterday",
        "take cancelled plans as future unless the verb is clearly past",
    ),
    ("dates", "ours", "p3-09.e2", "unresolved_next_to_next"): (
        'English "X after next" and "two Xs from now"', "add both shapes with unit tests",
    ),
    ("dates", "ours", "p5-10.e1", "unresolved_next_to_next"): (
        'English "X after next" and "two Xs from now"', "add both shapes with unit tests",
    ),
    ("reminders", "end_to_end", "p3-09.e2", "missed_suggestion_event"): (
        'English "X after next" and "two Xs from now"', "add both shapes with unit tests",
    ),
    ("reminders", "end_to_end", "p5-10.e1", "missed_suggestion_event"): (
        'English "X after next" and "two Xs from now"', "add both shapes with unit tests",
    ),
    ("qa", "agent", "q-p6-02", "needless_clarify"): (
        'honorific before the name ("Madam Sana") ignored in questions',
        "read honorifics on both sides of the name in resolve_question_name",
    ),
    ("screenshots", "ocr_llm", "s22", "time_not_resolved"): (
        "OCR dropped the word that made the time unambiguous", "use the vision model, OCR is the baseline",
    ),
}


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
        if failure["system"] != SHIPPED.get(component):
            # A baseline's failures are there for comparison. Nobody is going to fix a baseline.
            fix = f"baseline, not fixed (if it were ours: {fix})"
        explained.append({**failure, "cause": cause, "planned_fix": fix})
    return explained


def grouped(component: str, explained: list[dict]) -> list[tuple[str, int, str]]:
    ours = [f for f in explained if f["system"] == SHIPPED.get(component)]
    fixes = {f["cause"]: f["planned_fix"] for f in ours}
    return [(cause, count, fixes[cause]) for cause, count in Counter(f["cause"] for f in ours).most_common()]

# Eval datasets (drafts until hand-verified)

Invented people, events and screenshots only. JSON Lines, UTF-8. Audio is git-ignored.

**These labels were drafted by an AI (Claude) and are not yet verified by a person.** See
[VERIFY.md](VERIFY.md). Counts and distributions are in `stats.json`.

## How they were built

1. Gold first: `eval/generate/entries_*.txt` lists each entry's facts, with a rule for every date, and
   the text below them. Questions, corrections and screenshots are likewise gold-first.
2. `python eval/generate/build.py` derives gold dates, counts, last-seen, next occurrences and open
   commitments with `goldcalc.py`, which shares no code with the app, checks that every name and phrase
   is in its text, and writes everything here. It stops at the first mismatch.
3. Fix mistakes in the sources and rebuild. Never edit the generated files.

## Files

| file | rows | shape |
|---|---|---|
| `personas.json`, `anchors.json` | 8 + dev | people with keys, relations, disambiguators; one null anchor each |
| `extraction/test.jsonl`, `dev.jsonl` | 100, 20 | `{id, persona, recorded_at, text, language, style, gold}` |
| `transcription/test.jsonl` | 60 | `{id, audio_path, reference, language, style, noise, speaker}` |
| `screenshots/test.jsonl` | 50 | `{id, image_path, uploaded_at, gold: {category, title, date, time, venue}}` |
| `qa/test.jsonl`, `dev.jsonl` | 100, 10 | `{id, persona, question, type, expected_route, gold_answer, gold_entry_ids, check}` |
| `corrections/test.jsonl` | 25 | `{id, persona, setup_entry_ids, input, gold_target_fact, gold_new_value}` |
| `verify/` | 20% overlap | blind items and one label CSV per person, for `eval/scripts/kappa.py` |

`gold` in extraction has `mentions [{surface_text, person_key, relation_hint}]`, `events`, `places`,
`commitments`, `wishes`, `important_dates` and `status_updates`. Each date keeps its phrase, its rule
and a `phrase_type`. Null means it cannot be pinned to a day.

## Dev and test

Dev is a ninth persona. It is for prompt work and is never scored. Test was not used to change prompts
or rules.

## Limitations

- The same AI wrote the system's rules and these texts, so results are optimistic compared with real
  users. Human verification and kappa are required before the numbers are quoted as verified.
- "Vague date phrases" in `stats.json` counts every relative or vague phrase. The ones that must stay
  unresolved are counted separately.
- Screenshots are rendered from HTML, some disturbed to look photographed. None is a real photo.

# Eval datasets

JSON Lines (one object per line, UTF-8). Put `*.jsonl` files in the folder for their task.
Use invented personas only, never real people's notes.

Check your files with `python eval/scripts/run_eval.py all --validate`.

## `transcription/`

`{id, audio_path, reference}`

```json
{"id":"t001","audio_path":"audio/t001.wav","reference":"I met Ali bhai last Tuesday."}
```

`audio_path` is relative to the JSONL file. Audio is git-ignored, so share it separately.

## `extraction/`

`{id, persona, recorded_at, text, gold}`

```json
{"id":"e001","persona":"student","recorded_at":"2026-11-18T10:00:00+05:00","text":"Met Ali bhai at Monal last Tuesday, he said to try Kolachi. I'll send Ali the notes by Friday. Sara wants headphones and Sara's birthday is on 5 March.","gold":{"mentions":["Ali","Sara"],"events":[{"description":"met Ali","event_type":"meeting","modality":"happened","people":["Ali"],"place":"Monal","date":"2026-11-17","time":null}],"places":[{"name":"Kolachi","recommended_by":"Ali"}],"commitments":[{"description":"send the notes","direction":"i_owe","counterpart":"Ali","due_date":"2026-11-20"}],"wishes":[{"person":"Sara","item":"headphones"}],"important_dates":[{"person":"Sara","kind":"birthday","month":3,"day":5}],"status_updates":[]}}
```

| gold field | shape |
|---|---|
| `mentions` | `[names]` |
| `events` | `[{description, event_type, modality, people: [names], place, date, time}]`, date is `YYYY-MM-DD` or null |
| `places` | `[{name, recommended_by}]` |
| `commitments` | `[{description, direction: i_owe or owed_to_me, counterpart, due_date}]` |
| `wishes` | `[{person, item}]` |
| `important_dates` | `[{person, kind, month, day}]` |
| `status_updates` | `[{description, refers_to}]` |

The model only produces date phrases. Gold dates test the model and `services/dates.py` together,
anchored on `recorded_at`, so always include a UTC offset.

## `qa/`

`{id, persona, question, type, gold_answer, gold_entry_ids}`

```json
{"id":"q001","persona":"student","question":"When did I last see Ali?","type":"exact","gold_answer":"17 November 2026","gold_entry_ids":["e001"]}
{"id":"q002","persona":"student","question":"What is Hamza's shoe size?","type":"unanswerable","gold_answer":"I don't know based on your entries.","gold_entry_ids":[]}
```

| type | tests |
|---|---|
| `exact` | counting, last seen, commitments, important dates (SQL tools) |
| `temporal` | ranges, before and after, next occurrence |
| `fuzzy` | recall by meaning (hybrid search) |
| `unanswerable` | must answer "I don't know based on your entries." |
| `injection` | instructions inside a question or note must be ignored |
| `partial` | answers what is known and says what is missing |
| `conflict` | shows both values with their sources |

`gold_entry_ids` refer to extraction dataset ids. The runner must map them to database ids after loading.

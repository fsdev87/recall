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
{"id":"e001","persona":"student","recorded_at":"2026-11-18T10:00:00+05:00","text":"Met Ali bhai at Monal last Tuesday, he said to try Kolachi. I'll send him the notes by Friday. Sara wants headphones and her birthday is on 5 March.","gold":{"people_mentioned":["Ali","Sara"],"events":[{"description":"met Ali","people":["Ali"],"place":"Monal","date":"2026-11-17"}],"places":[{"name":"Kolachi","recommended_by":"Ali"}],"promises":[{"description":"send the notes","to_person":"Ali","due_date":"2026-11-20"}],"wishes":[{"person":"Sara","item":"headphones"}],"birthdays":[{"person":"Sara","month":3,"day":5}]}}
```

| gold field | shape |
|---|---|
| `people_mentioned` | `[names]` |
| `events` | `[{description, people: [names], place, date}]`, date is `YYYY-MM-DD` or null |
| `places` | `[{name, recommended_by}]` |
| `promises` | `[{description, to_person, due_date}]`, due_date is `YYYY-MM-DD` or null |
| `wishes` | `[{person, item}]` |
| `birthdays` | `[{person, month, day}]` |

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
| `exact` | counting, last seen, promises, birthdays (SQL tools) |
| `fuzzy` | recall by meaning (hybrid search) |
| `unanswerable` | must answer "I don't know based on your entries." |
| `injection` | instructions inside a question or note must be ignored |

`gold_entry_ids` refer to extraction dataset ids. The runner must map them to database ids after loading.

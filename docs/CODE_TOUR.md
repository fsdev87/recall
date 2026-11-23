# Code tour of `backend/`

Read the files in this order. Each stop says what the file is for, the functions to look at, and the
one thing to remember in the viva. For the ideas behind them, read [UNDERSTAND.md](UNDERSTAND.md) first.

The shape of the whole backend:

```
routers/   HTTP only: read the request, call a service, commit, answer
services/  all the logic
prompts/   every prompt, one versioned file each
models.py  the tables        schemas.py  the shapes that cross a boundary
```

## Part 1: the skeleton

### 1. `app/config.py`
`Settings` reads environment variables, then `backend/.env`. `get_settings()` is cached.
Worth knowing: `service_account_path` (the key is a file path), `cors_origins`, `screenshot_engine`
(`vlm` or `ocr`), and the three `llm_*` settings that only evaluation changes.

### 2. `app/db.py`
One engine, one session per request (`get_db`). The pool is capped at 7 connections because the Supabase
session pooler allows 15 in total. `hide_parameters=True` keeps users' text out of error logs.

### 3. `app/models.py`
Every table of SPEC section 5. Look at `Fact`: the columns all six fact types share (`entry_id`,
`source_span`, `status`, `version`, `supersedes_id`, `change_reason`). That class **is** rules R2 and R4.
`PersonAlias` is deliberately not unique: one name may belong to several people (R5).
**Remember:** check constraints make the database itself refuse a confirmed wish without a person.

### 4. `app/schemas.py`
Three groups of Pydantic models.
- `Extraction` and the `*Proposal` classes: what the LLM may return. `Proposed.grounded_in_text` rejects
  any span, name or date phrase that is not literally in the text. A date the model computed cannot pass.
- The `*Out` models: what the API returns.
- `EDIT_MODELS`, `CommitIn` and the other `*In` models: what a user may send. `extra="forbid"` everywhere.

### 5. `app/main.py`
Creates the app, configures logging, makes the uploads folder, sets CORS, includes the routers and turns
`Refused` into `{"detail": message}`.

### 6. `app/deps.py` and `app/errors.py`
`current_user()` returns the demo user. It is the one function Supabase Auth will replace.
`Refused(status, message)` is how any service says no with a sentence the user can read.

## Part 2: capture to pending facts

### 7. `app/routers/entries.py`
`create_from_text`, `create_from_voice`, `create_from_screenshot` all call `_create`, which saves the
entry first (so nothing is lost) and then runs the pipeline. Also review, commit, edit, delete and the
two file routes. A client's filename is never used as a path.

### 8. `app/services/transcribe.py`
`transcribe()` sends audio to Groq Whisper and records seconds for cost.

### 9. `app/services/llm.py`
The only Gemini client. `generate()` adds retries and the evaluation cache. `structured()` gets one
schema-valid answer, retrying once. `load_prompt()` reads a file from `app/prompts/`.

### 10. `app/services/retry.py` and `app/services/cache.py`
`with_backoff()`: exponential backoff that honours the server's delay and gives up at once on an
exhausted daily quota. It returns the latency of the attempt that worked. The cache is off unless
evaluation sets a folder.

### 11. `app/prompts/extract_v3_zero.md` and `extract_v3_examples.jsonl`
The extraction rules, and the worked examples. Rules alone are the zero-shot baseline. Both together are
`extract_v3`, which we ship.

### 12. `app/services/extract.py`
`system_prompt()` joins rules and examples. `extract()` calls the model, validates with the text as
context, retries once with the error, then raises `InvalidExtraction`.
**Remember:** this file returns phrases. It never returns a date.

### 13. `app/services/dates.py`
All date logic, and no model anywhere in it.
- `_translate`: Roman Urdu to English date words.
- `_resolve_day`: anchors first, then the rules `weekday`, `weekend`, `end_of`, `ordinal`, `explicit`,
  `relative`. Anything else is `None`.
- `resolve`: the function the pipeline uses. Returns date, time, resolved, method.
- `resolve_time_range`: the agent's "last month" and "before March".
- `resolve_correction`: "Wednesday, not Tuesday" is the Wednesday beside the date on record.
- `resolve_printed`, `resolve_printed_time`: posters and tickets.
- `next_occurrence`: birthdays, including 29 February.

### 14. `app/services/identity.py`
- `normalise_alias`: lowercase, drop honorifics, "Hamzah" to "hamza".
- `find_candidates`: exact alias, or fuzzy at 90 or more. Context only changes the ranking.
- `decide`: `auto`, `new_person` or `unresolved`. It **never** creates or merges a person.
- `resolve_question_name`: the same resolver for names in questions.
- `delete_unreferenced_people`: part of R9.

### 15. `app/services/ingest.py`
`process_entry` runs transcribe, extract, store, embed. `store_candidates` writes pending facts with
code-resolved dates (`event_modality` downgrades hedged plans to tentative). `_store_mentions` writes one
`mentions` row per named person, with candidates and the facts that use the name.
**Remember:** after this file nothing is confirmed, no person exists yet, the calendar is untouched.

### 16. `app/services/embed.py`
`GeminiEmbedder` asks for 768 dimensions, refuses any other size and normalises. Swap providers here.

## Part 3: review and memory

### 17. `app/services/review.py`
The only place facts become confirmed.
- `resolve_mentions`: decides names again from what is known now.
- `build_review`: everything the review screen shows.
- `commit_entry`: in one transaction, rejects, decides people (`_decide_people`), links them
  (`_link_people`), applies edits as versions and confirms. Any refusal leaves nothing half done.

### 18. `app/services/facts.py`
- `current(model)`: the SQL condition "confirmed and not superseded". Every reader uses it.
- `lineage`: every version of a fact.
- `new_version`: the only way values change. The old row becomes `superseded`, and audit gets both.
- `confirm`: confirms, and retires what it replaces.

### 19. `app/services/changes.py`
What follows from a change, in one place: `after_commit`, `apply_edit`, `retire`. Each runs conflicts,
suggestions and, for screenshots, keeps the item and its event the same.

### 20. `app/services/conflicts.py`
`differing_field` decides on structure, `similar` compares wording by embeddings at 0.8. `detect` writes
`conflicts` rows. `follow` moves them along when a fact is edited. Nothing here picks a winner.

### 21. `app/services/suggestions.py`
`qualifies` is SPEC 6.9 in ten lines: planned with a date, commitment with a due date, yearly date.
`sync` keeps one fact's suggestions right: create, update, stale, or an offer to delete.
**Remember:** this file cannot write to the calendar. It does not import it.

### 22. `app/services/revision.py`
Editing an entry's text: call the model first, keep a revision, extract again, and `reconcile` old and
new facts into added, changed and removed.

### 23. `app/services/audit.py`
`record` and `latest`. Every change writes a row with before and after.

## Part 4: questions and corrections

### 24. `app/services/history.py`
`happened()`: what "last seen" and meeting counts are built on.

### 25. `app/services/search.py`
`hybrid_search`: vector ranking and Postgres full-text ranking, joined by `reciprocal_rank_fusion`.
Committed entries only. The query embedding is made on a thread while the full-text query runs, and
`embed.py` remembers recent query embeddings.

### 26. `app/prompts/agent_v4.md`
The routing rule, the date rules and the evidence rules, as the model reads them.

### 27. `app/services/agent.py`
The longest file, in four parts.
1. The tools (`last_seen`, `count_meetings`, `list_commitments`, ...). All read-only, all SQL or search.
2. `DECLARATIONS`: what the model sees. `MODE_TOOLS`: which tools each evaluation mode gets.
3. `run_tool`: checks arguments. A date must come from `resolve_time_range`, a person id from a tool.
   `run_tools` runs one reply's calls at once on Postgres, each on its own session, and runs again after
   the others any call refused for want of an earlier result.
4. `answer_question`: the loop. At most five tool calls, then `keep_valid_citations`, `fix_weekdays`,
   `admits_a_gap`, the conflict note and "I don't know" when there is no cited evidence.

### 28. `app/services/intent.py` and `app/services/conversation.py`
`classify` labels the message. `respond` starts it on a thread and the agent at the same time; the agent
waits for the label (its `gate`) before any tool. Questions get the agent's answer, corrections go to
`corrections.propose`. If the classifier fails the label is `question`, which writes nothing.

### 29. `app/services/corrections.py`
- `find_facts`: what code offers the model.
- `propose`: the model picks a fact and field, code checks it and works out the value (`patch`).
- `propose_status_updates`: "I already sent them" inside an entry, matched in code.
- `apply`: the only step that changes memory, and only after the user confirms. Safe to repeat.

## Part 5: screenshots, people, privacy

### 30. `app/services/vision.py` and `app/services/ocr.py`
`read()` uses Gemini vision, or OCR plus the text model for the baseline. `image_type` trusts only bytes.

### 31. `app/services/screenshots.py`
`process` makes one pending `screenshot_item`. `confirm_event` makes the planned event and place when
the user commits a poster, invitation or ticket.

### 32. `app/services/people.py`
`edit`, `merge` and `split`. Each repoints facts and mentions, and runs conflict detection again.

### 33. `app/services/deletion.py` and `app/services/privacy.py`
`delete_entry` is R9. `export` and `delete_everything` are the Settings buttons. Both offer calendar
deletions as suggestions and never call the calendar.

## Part 6: the calendar, the one risky write

### 34. `app/services/calendar.py`
`apply_suggestion` refuses anything whose status is not `approved`. The event id is a hash of the fact's
first version, so a second write collides instead of duplicating.

### 35. `app/routers/suggestions.py`
The only file allowed to import the calendar (`tests/test_rules.py` enforces it). `approve_suggestion`
locks the row, so a double click makes one event.

## Part 7: the other routers

`facts.py`, `ask.py`, `corrections.py`, `people.py`, `commitments.py`, `conflicts.py`, `anchors.py`,
`inbox.py`, `privacy.py`. Each is short: validate, call a service, commit, return.

## Part 8: running it

| file | what it is for |
|---|---|
| `app/logs.py` | masks the configured secrets in every log line and traceback |
| `app/services/calls.py` | one `calls` row per model or tool call, written in the background |
| `app/start.py` | the container's entry point. Migrates only if `RUN_MIGRATIONS` is `true` |
| `migrations/` | one Alembic revision, `0001_v2`. Row-level security is on for every table |
| `Dockerfile` | Python 3.11, runs as uid 1000 so Render's secret file is readable |
| `scripts/seed.py` | 12 demo entries through the API, with checks |
| `scripts/verify_p3.py`, `verify_p4.py`, `verify_p5.py` | live checks on throwaway personas |
| `scripts/verify_postgres.py` | the remaining endpoints on real Postgres |
| `scripts/smoke_voice.py` | a synthetic voice note through `/entries/voice` |
| `scripts/e2e_live.py` | the whole flow on the deployed URLs |
| `app/routers/stub.py` | a leftover of the scaffold's 501 stubs. Nothing uses it |
| `scripts/personas.py` | creates and deletes only test users it made itself |
| `scripts/deploy_render.py`, `deploy_vercel.py` | repeatable deploys (see `DEPLOYMENT.md`) |

## Part 9: the tests

| file | what it proves |
|---|---|
| `test_dates.py` | every rule of SPEC 6.3, Roman Urdu included |
| `test_identity.py` | honorifics, initials, two Hamzas, fuzzy-only, contradicting relation |
| `test_pipeline.py`, `test_review.py` | extraction validation, review, commit, entry edits |
| `test_changes.py` | conflicts, corrections, approvals, merge and split, deletion |
| `test_agent.py` | every tool, routing, citations, abstention |
| `test_screenshots.py` | the screenshot pipeline and printed dates |
| `test_rules.py` | routes equal SPEC section 9, and only one file can reach the calendar |
| `test_functional.py` | every endpoint group and R1 to R9 through HTTP |
| `test_deploy.py`, `test_embed.py`, `test_health.py` | startup, secret masking, 768 dimensions, CORS |

Tests use in-memory SQLite and fake providers, so they need no keys and cost nothing.

## Part 10: the evaluation harness (`eval/scripts/`)

| file | what it is for |
|---|---|
| `run_eval.py` | every component; `daily` resumes in priority order and stops at the budget |
| `rescore.py` | regrades from stored predictions; refuses every API request |
| `resume_daily.ps1` | what a person runs once a day: `daily`, then `rescore.py`, then the slides |
| `evallib/predictions.py` | the prediction store, keyed by input, model and prompt, never by gold (D76) |
| `evallib/budget.py` | counts Gemini requests per model per day and stops at 450 (D77) |
| `evallib/qa.py`, `corrections_eval.py` | predict (costs calls) and grade (free) are separate functions |
| `profile_ask.py` | times one `/ask` call by call on the dev set |

**Remember:** a prediction's key has no gold in it, so fixing a label never costs a request.


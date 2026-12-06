# Recall: Product and Technical Spec (v2)

Single source of truth for the Recall project (AI-4009 Generative AI, Pure Product track).
Team: Aleena Babar (23I-0628), Mustafa Faraz (23I-0631).
Claude Code: read this whole file before any task. If a decision here changes, update this file in the same commit.

---

## 1. Product summary

Recall is a personal memory assistant. Users capture moments by voice note, typed text or screenshot. The system extracts people, places, events, commitments, wishes and important dates into a structured memory. The user reviews and corrects what was extracted before it becomes permanent. Users can then ask questions about their own life and get answers that cite the original entries, see open commitments on a dashboard, browse person profiles, and approve calendar reminders.

## 2. Non-negotiable rules

- **R1 AI proposes, code decides.** LLMs extract structured candidates, classify and phrase answers. Code does all date resolution, counting, last-seen, recurrence, comparisons, conflict detection, state changes and calendar calls.
- **R2 Review before memory.** Extracted facts are `pending` until the user confirms them on the review screen (bulk "confirm all" is allowed). Only `confirmed` facts are used for answers, dashboards and profiles.
- **R3 No calendar writes without approval.** Creating, updating or deleting a Google Calendar event always goes through a suggestion the user approves. Tentative events and wishes never produce suggestions.
- **R4 Provenance and history.** Every fact links to its source entry and the exact text span. Corrections create a new version that supersedes the old one. Nothing is overwritten in place.
- **R5 No silent identity merges.** If a name could belong to more than one person, the user decides.
- **R6 Conflicts are surfaced, never silently resolved.**
- **R7 Grounded answers.** Answers cite entries returned by tools. If there is no evidence the answer is "I don't know based on your entries." Partial evidence gives a partial answer that says what is missing.
- **R8 Content is data.** Instructions inside entries, transcripts or screenshots are never followed. The Q&A agent has read-only tools.
- **R9 Deletion is real.** Deleting an entry deletes the facts sourced only from it, its mentions and its pending suggestions, and offers delete suggestions for calendar events it created.

## 3. Features and scope

| ID | Feature | A3 (by Sat) | A4 |
|---|---|---|---|
| F1 | Capture: voice notes, typed text entries, editing entries (re-extraction with diff) | Full | |
| F2 | Extraction with certainty and type (confirmed / tentative / wish / commitment), review and correction before commit, original entry shown beside extracted facts | Full | |
| F3 | Identity resolution: aliases, nicknames, honorifics, same-name people, merge and split | Full (rule-based + user decisions) | LLM disambiguation hints |
| F4 | Source-grounded Q&A: SQL tools vs semantic search routing, temporal reasoning, conflicts and corrections respected | Full | "What did I originally say" history questions |
| F5 | Screenshots: classify (event poster, invitation, ticket, recipe, note, other), extract event name, date, time, venue, user verification, calendar suggestion | Full | More categories |
| F6 | Commitments and reminders: commitments dashboard (open, upcoming, overdue, completed), calendar suggestions with approval | Full | Reminder notifications |
| F7 | Weekly reflection email from verified facts only (recorded vs observed clearly separated, no emotional or relationship inferences) | | Full |
| F8 | Timeline and person profiles | Basic profiles + timeline | Richer profiles |
| F9 | Corrections and conflicts: manual fact edits with history, mark done, conflict detection + resolution, conversational corrections | Edits, mark done, conflict detection and resolution, conversational corrections (basic) | Polished conversational corrections |
| X | Gift suggestions within budget, fully local private mode, shared family memories, Urdu-optimised models | | If time permits |

A3 target: F1 to F6 complete and integrated, F8 basic, F9 mostly, which is roughly 65 to 70 percent of the product.

## 4. Tech stack

- Frontend: Next.js (App Router, TypeScript, Tailwind) on Vercel.
- Backend: FastAPI (Python 3.11), SQLAlchemy 2.0, Alembic, on Render (Docker; Oregon since A4, D92).
- Database: Supabase Postgres + pgvector (Singapore), session pooler connection.
- File storage: `services/storage.py` (D88): local folder (development, Docker), the `stored_files` table (deployed) or a Supabase Storage private bucket.
- Speech-to-text: Groq Whisper (`whisper-large-v3`, compare `whisper-large-v3-turbo`).
- LLM: Gemini Flash via `google-genai` (structured output + function calling + vision).
- Embeddings: Gemini `gemini-embedding-2` at 768 dims (`output_dimensionality=768`, matching `vector(768)`) behind an interface so BGE-M3 can be compared.
- Keyword search: Postgres full-text (tsvector); fused with vectors by reciprocal rank fusion.
- Fuzzy matching: `rapidfuzz`. Dates: `dateparser` + custom rules.
- Calendar: Google Calendar API with a service account writing to a shared test calendar.
- Evaluation: `jiwer`, custom scripts, LLM-as-judge with a fixed rubric for fuzzy answers.

## 5. Data model

Every fact table has these common columns:
`id, user_id, entry_id (source), source_span, status [pending|confirmed|rejected|superseded], version int, supersedes_id null, change_reason null [extraction|user_edit|correction|entry_edit], created_at, confirmed_at null`

- `users(id, name, email null unique, password_hash null, settings jsonb, created_at)`: A4 accounts (D89). Without `AUTH_SECRET` every request is `DEMO_USER_ID`.
- `user_anchors(id, user_id, name, aliases text[], date null)`: reference dates such as Eid, exams end, mids, semester start. Seeded with names and null dates; user fills them in.
- `entries(id, user_id, kind [voice|text|screenshot], recorded_at, created_at, updated_at, audio_path null, image_path null, raw_text, status [processing|review|committed|failed], prompt_version, model, embedding vector(768), tsv tsvector generated from raw_text)`.
- `entry_revisions(id, entry_id, raw_text, created_at)`: history of text edits.
- `people(id, user_id, display_name, disambiguator null, relation null, notes null, merged_into_id null, created_at)`. `disambiguator` separates same-name people, e.g. "Hamza (uni)" vs "Hamza (cousin)".
- `person_aliases(id, user_id, person_id, alias_normalised, source [user|extraction])`. NOT unique per user: one alias may point to several people. Index on `(user_id, alias_normalised)`.
- `mentions(id, user_id, entry_id, surface_text, source_span, person_id null, resolution [auto|user_confirmed|new_person|unresolved], candidates jsonb, score float)`: the identity resolution record for every name in every entry.
- `events(... common, description, event_type [meeting|occasion|other], event_date null, event_time null, date_phrase null, date_resolved bool, modality [happened|planned|tentative|cancelled], place_id null)` + `event_people(event_id, person_id)`.
- `places(... common, name, place_type null, recommended_by_person_id null, note null)`.
- `commitments(... common, description, direction [i_owe|owed_to_me], counterpart_person_id null, due_date null, date_phrase null, date_resolved bool, state [open|done|cancelled], completed_at null, completed_by_entry_id null)`.
- `wishes(... common, person_id, item, note null)`.
- `important_dates(... common, person_id, kind [birthday|anniversary|other], month, day, year null)`.
- `screenshot_items(... common, category [event_poster|invitation|ticket|appointment|recipe|note|receipt|contact|other], title null, event_date null, event_time null, venue null, fields jsonb)`.
- `conflicts(id, user_id, fact_type, fact_a_id, fact_b_id, field, status [open|resolved], resolution null [a|b|both_valid|edited], created_at, resolved_at null)`.
- `calendar_suggestions(id, user_id, entry_id, source_fact_type, source_fact_id, action [create|update|delete], title, start_date, start_time null, all_day bool, recurrence null, status [suggested|approved|dismissed|created|failed|stale], calendar_event_id null, created_at, decided_at null)`.
- `pending_corrections(id, user_id, input_text, fact_type, fact_id, field, old_value, new_value, status [proposed|applied|dismissed], created_at)`.
- `audit_log(id, user_id, actor [user|system|agent], action, target_type, target_id, before jsonb, after jsonb, created_at)`.
- `calls(id, entry_id null, kind, model, prompt_version, latency_ms, tokens_in, tokens_out, cost_usd, ok, error null, created_at)`: every model and tool call, used for latency and cost evaluation. `error` is the exception type only (A4).
- A4 (migration `0002_a4`): `stored_files(name, content_type, size, data, created_at)` (D88); `reflections(id, user_id, week_start, content jsonb, model, prompt_version, emailed_at, created_at)`, one per user and week (D90); `notifications(id, user_id, key, kind [overdue|due_soon|event_soon|birthday], title, due_date, fact_type, fact_id, read_at, emailed_at, created_at)`, unique per user and key.

"Current" facts = `status = confirmed` and not superseded. All SQL tools, dashboards and profiles read current facts only.

## 6. Pipelines

### 6.1 Capture
- Voice: save audio, transcribe with Groq Whisper, `raw_text` = transcript.
- Text: `raw_text` = typed text. Optional `recorded_at` (defaults to now).
- Screenshot: see 6.8.
- Entry is created with `status = processing`, then moves to `review` after extraction.

### 6.2 Extraction (LLM, structured output)
The LLM returns (never computed dates, only phrases):
```
mentions: [{surface_text, relation_hint?, source_span}]
events: [{description, event_type, people: [surface names], place?, date_phrase?, time_phrase?, modality: happened|planned|tentative|cancelled, source_span}]
places: [{name, place_type?, recommended_by?, note?, source_span}]
commitments: [{description, direction: i_owe|owed_to_me, counterpart?, date_phrase?, source_span}]
wishes: [{person, item, source_span}]
important_dates: [{person, kind, date_phrase, source_span}]
status_updates: [{description, refers_to?: "commitment"|"event", source_span}]   # e.g. "I already sent those notes"
```
Rules: "might", "maybe", "probably", "inshallah if" -> `tentative`. Wishes are never commitments. Every `source_span` must be an exact substring of `raw_text` (validated in code). Pydantic validation; on failure retry once with the error; then mark the entry `failed` with the raw output kept for debugging. Prompts are versioned files in `app/prompts/` and the version is logged with every call.

### 6.3 Date resolution (code only, `services/dates.py`)
Input: phrase, `recorded_at`, direction hint (past for happened events, future for planned events and commitments). Output: `{date or null, time or null, resolved: bool, method}`.
Handles: explicit dates, weekdays ("last Tuesday", "next Friday", "next to next Friday"), "tomorrow", "day after tomorrow", "kal" (past or future by direction), "parson", "next week" (Monday of next week), "in two weeks", "end of the month", "on the 14th" (nearest 14th in the right direction), and anchor phrases ("after Eid", "after exams", "before mids") through `user_anchors`. If the anchor has no date or the phrase cannot be parsed: `resolved = false`, keep the phrase, never guess. Self-corrections in speech ("Tuesday, no wait, Wednesday") are handled by extraction returning the corrected phrase.

### 6.4 Identity resolution (code, `services/identity.py`)
1. Normalise: lowercase, strip honorifics (bhai, bhaiya, baji, api, apa, sahab, sb, sir, madam, uncle, aunty, khala, mamu, chacha), trim, collapse spaces, simple spelling variants (trailing "h": Hamzah -> hamza).
2. Candidates: people whose aliases equal the normalised name. Single letters or initials ("H") match only aliases the user registered explicitly. Fuzzy matches (rapidfuzz ratio >= 90) are added as candidates but never auto-linked.
3. Context score per candidate (deterministic): relation words in the entry vs the person's `relation` ("cousin", "classmate", "teacher"), overlap of co-mentioned people with the candidate's past co-mentions, overlap of places.
4. Decision:
   - exactly one exact-alias candidate and no contradicting relation -> `auto` link (still shown on review, user can change it);
   - no candidates at all -> propose a new person;
   - otherwise (several candidates, fuzzy only, or contradicting relation) -> `unresolved`; the review screen asks the user, showing each candidate's disambiguator, relation, last seen and a recent snippet.
5. User actions: link to existing, create new (with disambiguator), merge two people (repoints all mentions and facts, logged, aliases combined), split (move selected mentions to a new person).
Q&A uses the same resolver for names in questions; if ambiguous, the agent asks "Which Hamza: Hamza (uni) or Hamza (cousin)?".

### 6.5 Review and commit
`GET /entries/{id}/review` returns: original raw_text (and audio or image URL), all pending facts with their spans, mentions with candidates and decisions, date resolutions (resolved or not), and which facts will create calendar suggestions on commit.
The user can edit any field, reject any fact, resolve mentions, then `POST /entries/{id}/commit`. On commit, in one transaction: facts become `confirmed`, mentions are finalised, conflict detection runs (6.6), status updates are matched to open commitments as correction proposals (6.7), and calendar suggestions are created (6.9).

### 6.6 Conflict detection (code)
After commit, compare new confirmed facts with existing current facts:
- same person, same important_date kind, different month or day;
- same event (same people set, description similarity >= 0.8 by embeddings, dates within 7 days) with different date or time;
- the same commitment open in one fact and done in another.
Create a `conflicts` row. Never auto-pick. Q&A answers that touch a conflict show both values with sources (`answer_type = conflict`). The user resolves on the Conflicts page: keep A, keep B, both valid (e.g. two different meetings), or edit.

### 6.7 Corrections and updates
- Manual edit of any fact (`PATCH /facts/{type}/{id}`): new version, old one `superseded`, `audit_log` entry.
- Mark commitment done: `POST /commitments/{id}/done`.
- Entry text edit (`PATCH /entries/{id}`): store a revision, re-extract, show a diff on review (added, changed, removed facts) before commit.
- Conversational corrections: the input box sends text to `POST /ask`. An intent classifier (LLM, structured) labels it `question | correction | status_update`. For corrections ("That meeting was on Wednesday, not Tuesday", "I already sent those notes"), the agent uses read-only tools to find the target fact and proposes a structured patch saved in `pending_corrections`. The user confirms; code applies it as a new version. Linked calendar events get an `update` suggestion. No duplicate records.

### 6.8 Screenshots (F5)
Upload image -> Gemini vision with schema `{category, title, date_text, time_text, venue, other_text, confidence}`. `raw_text` = all text read from the image (searchable). Dates resolved by `dates.py` with upload time as the anchor. Review shows the image beside the fields. On commit: an `events` fact (modality planned) + a `screenshot_items` row + a calendar suggestion. Baseline to compare: Tesseract OCR + text LLM vs direct VLM.

### 6.9 Calendar suggestions (F6)
Created on commit only for: confirmed `planned` events with a resolved date, commitments with a resolved due date, important dates (yearly recurrence), screenshot events. Never for tentative events, wishes or unresolved dates. Approve -> code calls the Calendar API, stores `calendar_event_id`, no duplicates (check before creating). When a source fact is superseded, its suggestion becomes `stale` and an `update` suggestion is created. Development uses only the "Recall Demo" test calendar.

## 7. Q&A agent (F4)

### 7.1 Routing
Gemini function calling with read-only tools. The system prompt states the routing rule and the router decision is logged and evaluated:
- exact, temporal and aggregate questions (when, last, first, how many, how often, before or after, next birthday, what is due) -> SQL tools;
- descriptive or fuzzy questions (what did X say, what café, what did we talk about) -> `search_entries`;
- mixed questions -> both.

### 7.2 Temporal reasoning
The LLM never computes dates. It passes the question's time phrase to `resolve_time_range` (code, relative to now), then calls SQL tools with real dates. Recurring dates (birthdays) use `next_occurrence` in code. Only current (confirmed, non-superseded) facts are used, so corrected information is respected automatically.

### 7.3 Tools
`resolve_time_range(phrase)`, `resolve_person(name)`, `last_seen(person_id, before?)`, `list_meetings(person_id, start, end)`, `count_meetings(person_id, start, end)`, `get_important_dates(person_id)`, `next_occurrence(person_id, kind)`, `list_commitments(state?, direction?, person_id?, due_before?)`, `get_person_profile(person_id)`, `list_conflicts(person_id?)`, `search_entries(query, start?, end?, person_id?)`. Every tool returns data plus the entry ids it used.

### 7.4 Output
`{intent, answer, answer_type [full|partial|unknown|conflict|clarify|correction_proposed], citations [{entry_id, recorded_at, snippet}], tools_used, route [sql|rag|both], latency_ms, correction?}`. Cited ids must come from tool results (validated in code; others dropped). Max 5 tool calls. Modes for evaluation: `agent | sql_only | rag_only`.

## 8. Screens (frontend)

1. **Capture** (`/`): record voice, type text, upload screenshot. After processing, go to Review.
2. **Review** (`/review/[entryId]`): original entry on the left (text, audio player or image), extracted items on the right grouped by type with certainty badges (confirmed, tentative, wish, commitment). Each item editable, rejectable. Names show their identity decision; unresolved names show candidate cards ("Hamza (uni), last seen 3 Nov" / "Hamza (cousin)" / "New person"). Dates show resolved date or "date unclear". Shows which items will create calendar suggestions. Confirm all / Confirm button.
3. **Inbox** (`/inbox`): entries waiting for review, open conflicts, pending corrections, pending calendar suggestions.
4. **Ask** (`/ask`): one box for questions and corrections. Shows answer, citations as cards, route + tools + latency in small text, styles per answer_type, inline approve/dismiss for proposed corrections, a picker for `clarify`.
5. **Commitments** (`/commitments`): tabs: I owe, Owed to me, Upcoming events (next 14 days), Overdue, Completed. Mark done.
6. **People** (`/people`, `/people/[id]`): profile with aliases, disambiguator, relation, last seen, meetings in the last 30 days, important dates, wishes, open commitments, recent interactions, each linking to entries. Merge and split actions. Edit name, disambiguator, relation.
7. **Timeline** (`/entries`, `/entries/[id]`): entries newest first; detail shows original, facts with versions, edit text, delete.
8. **Reminders** (`/reminders`): calendar suggestions, approve or dismiss, history.
9. **Conflicts** (`/conflicts`): both values with sources; keep A, keep B, both valid, edit.
10. **Settings** (`/settings`): important dates (anchors), processing mode notice (cloud), export my data, delete all my data.

## 9. API

- `GET /health`
- `POST /entries/voice` (multipart), `POST /entries/text {text, recorded_at?}`, `POST /entries/screenshot` (multipart: `image`, `recorded_at?`)
- `GET /entries`, `GET /entries/{id}`, `PATCH /entries/{id} {raw_text}`, `DELETE /entries/{id}`
- `GET /entries/{id}/review`, `POST /entries/{id}/commit {edits?, rejected?, mention_decisions?, keep?}`
- `POST /entries/{id}/retry` (B4, A4: a failed entry runs through its pipeline again)
- `POST /entries/{id}/mentions/{mention_id}/hint` (F3, A4: a checked model hint for an ambiguous name; never links)
- `GET /entries/{id}/audio`, `GET /entries/{id}/image`
- `GET /facts/{type}/{id}/history`, `PATCH /facts/{type}/{id} {changed fields}`
- `POST /ask {text, mode?}` (503 when the free daily AI quota is used up)
- `POST /corrections/{id}/apply`, `POST /corrections/{id}/dismiss`
- `GET /people`, `GET /people/{id}` (includes `mentions`), `PATCH /people/{id} {display_name?, disambiguator?, relation?, notes?, add_aliases?}`, `POST /people/{id}/merge {other_id}`, `POST /people/{id}/split {mention_ids, display_name, disambiguator?}`
- `GET /commitments?state=&direction=`, `POST /commitments/{id}/done`, `GET /dashboard`
- `GET /conflicts?status=`, `POST /conflicts/{id}/resolve {resolution, edit?}`
- `GET /suggestions?status=`, `POST /suggestions/{id}/approve`, `POST /suggestions/{id}/dismiss`
- `GET /anchors`, `PUT /anchors/{id} {date}`
- `GET /inbox`
- `GET /export`, `DELETE /me/data`
- A4 accounts (D89): `POST /auth/signup {name, email, password}`, `POST /auth/login {email, password}` (both return `{token, user}`), `GET /auth/me`, `PUT /auth/me/settings {reflection_email, reminder_email}`. With `AUTH_SECRET` set, every other route except `/health` needs `Authorization: Bearer <token>` (file routes also accept `?token=`)
- A4 weekly reflection (F7, D90): `GET /reflections`, `POST /reflections {week_start?}` (builds or rebuilds one week from confirmed facts), `POST /reflections/{id}/email` (503 when email is not configured)
- A4 reminder notifications (F6): `GET /notifications` (stores new ones, returns unread), `POST /notifications/{id}/read`, `POST /notifications/read-all`
- A4 scheduled jobs, called by GitHub Actions with the `X-Jobs-Secret` header: `POST /jobs/weekly-reflections`, `POST /jobs/reminders`

## 10. Privacy and security

- **Processing modes.** A3 runs in cloud mode: audio goes to Groq, text and images go to Gemini. This is stated in Settings. A local extraction model alone would not be private if audio still goes to a cloud API, so the local mode (A4, extended) is all-local: faster-whisper, Ollama (Qwen 2.5 7B), local embeddings; only Calendar calls leave the device.
- **Storage.** Supabase Postgres is encrypted at rest; TLS in transit; uploads in a private location; keys only on the server; service account JSON never committed.
- **Access.** A3: single demo user. A4 (D89): accounts with email and password (scrypt hashes, signed 14-day tokens); every query is scoped to the signed-in user's `user_id`; row-level security stays on with no policies, so Supabase's public roles read nothing.
- **Deletion and inspection.** Users can view and delete any entry and every derived fact, export all data as JSON, and delete everything. Calendar events created by Recall are offered for deletion.
- **No inferences.** The system never infers health, emotions, relationship quality or personality. The weekly reflection (A4) uses verified facts only and labels anything summarised as a summary of recorded entries.
- **Free API tiers** may use data for model improvement; for real users the paid tier is required (cost in the business plan). Test data is synthetic.

## 11. Evaluation (each component separately)

| Component | Metrics | Baseline / alternative |
|---|---|---|
| Transcription | WER, CER overall, by language (en vs mixed) and noise level | whisper-large-v3 vs turbo |
| Extraction | Per-type P/R/F1, certainty/modality accuracy, commitment direction accuracy, schema-valid rate | zero-shot vs few-shot prompt (local Qwen in A4) |
| Date resolution | Accuracy by phrase type, false-resolution rate (resolved when it should be unclear) | dateparser alone vs dateparser + our rules |
| Identity resolution | Mention-to-person P/R/F1, incorrect merge rate, duplicate person rate, ambiguous cases correctly escalated | exact-match only vs our resolver |
| Q&A | Accuracy by type (exact, fuzzy, temporal, unanswerable, partial, conflict, injection), router accuracy, citation P/R, abstain rate, hallucination rate on unanswerable | sql_only vs rag_only vs agent |
| Commitments and reminders | Missed commitments, incorrect suggestions, tentative wrongly suggested, duplicate events, events created without approval (must be 0) | |
| Screenshots | Category accuracy, field accuracy (title, date, time, venue) | Tesseract + LLM vs VLM |
| Corrections | Correct target fact rate, duplicates created (must be 0) | |
| System | Latency p50/p95 per pipeline, cost per request, failure rate, functional test pass rate | |

**Datasets** (synthetic, in `eval/datasets/`, dev and test kept separate, dev only for prompt work):
- At least 8 scenario personas with varied names, same-name people, nicknames and honorifics, relationships, informal speech, Roman Urdu mixing, incomplete information, conflicting memories and corrections.
- About 120 text entries (100 test, 20 dev); 60 of the test entries also recorded as audio with varied speakers, styles and noise.
- 50 screenshots (event posters, invitations, tickets, recipes, notes, others).
- About 100 Q&A items, at least one third unanswerable or partial, plus conflict and injection items.
- About 25 correction items and 30+ functional API tests.
- Labels are independently verified: one member writes, the other checks; 20 percent double-labelled with Cohen's kappa reported.

## 12. Implementation phases

| Phase | Owner | Content | Done when |
|---|---|---|---|
| P1 | Mustafa | Scaffold, full schema, migrations, seed, health | `alembic upgrade head` works on Supabase, tests pass |
| P2 | Mustafa | Capture (voice, text), extraction, dates, identity resolution, review + commit | Seed entries go through review and commit with correct dates and identities |
| P3 | Mustafa | Commitments, conflicts, corrections, calendar suggestions + approval, dashboard, profiles | Conflict, correction and approval flows pass their tests |
| P4 | Mustafa | Q&A agent with routing, temporal tools, modes | Reference questions answered correctly with citations |
| P5 | Mustafa | Screenshots pipeline | Poster upload -> review -> suggestion -> approved event |
| P6 | Mustafa | Deploy (Render) | Live URL healthy |
| F1-F3 | Aleena | Frontend screens in section 8, Vercel deploy | All screens work against the live API |
| D1 | Both (built by Claude Code) | Datasets (generated by AI, checked by an independent AI annotator and adjudicated by Claude; no human labels, D83) | Files in `eval/datasets/` with stats |
| E1 | Mustafa | Evaluation harness + results + functional tests | Results tables + failure CSVs |
| Docs | Aleena | Proposal (13 sections), diagrams, Lean Canvas | PDF ready |

---

## Decisions

Choices made from 22 Nov 2026 onwards, where the sections above left something open or could not be followed as written. Where one differs from the text above, the decision applies.

### Differs from the text above

- **D1 Embeddings (§4).** v2 first named `text-embedding-004`, which was shut down on 14 Jan 2026. §4 now names the model in use, `gemini-embedding-2` (`EMBEDDING_MODEL`). It returns 3072 dims by default, so `services/embed.py` requests 768 explicitly, rejects any other size and re-normalises the shortened vector (checked against the live API on 22 Nov 2026).
- **D2 RLS (§4, §10).** Row-level security is already on for every table, with no policies. Supabase otherwise serves `public` tables to anyone with the anon key. Per-user policies are still A4.
- **D3 Nullable columns (§5).**
  - `calendar_suggestions.entry_id`: a delete suggestion must outlive its deleted entry (R9).
  - `wishes.person_id`, `important_dates.person_id`, `.month`, `.day`: empty while awaiting review, because identities and dates are never guessed. Check constraints require them once `status = confirmed`, so commit must resolve or reject such facts.
  - `entries.raw_text`: empty until transcribed.
- **D4 Tool arguments (§7.3).** `next_occurrence` can omit `person_id` and also takes `start` and `end`, so "whose birthday is next" needs no comparison by the LLM. All ranges are inclusive, including `before` and `due_before`.
- **D5 `options` in the `/ask` response (§7.4).** Added for the `clarify` picker in §8.

### Data

- **D6 Models.** `GEMINI_MODEL` defaults to `gemini-3.5-flash-lite`. `APP_TIMEZONE` (default `Asia/Karachi`) is the clock for "today" and for resolving phrases.
- **D7 Linking pending facts to names.** §5 has no column for this, so `mentions.candidates` is `{people: [candidate], facts: [{type, id, role}]}`. Commit uses `facts` to fill in person links once the user decides.
- **D8 Raw extraction.** The validated extraction (including `time_phrase` and `status_updates`, which have no columns) is kept in `audit_log` as `entry.extracted`. Invalid output is kept as `entry.extraction_failed`. Both are erased with the entry.
- **D9 Fact type names** in URLs and `*_type` columns are singular: `event, place, commitment, wish, important_date, screenshot_item`.
- **D10 JSON values.** `pending_corrections.old_value` and `new_value` are jsonb, so dates, numbers and text all fit.
- **D11 Anchors.** Seeded names: Eid, exams end, mids, semester start, with a few aliases and null dates.
- **D12 Migration.** The single initial revision is `0001_v2`, so a database still on v1's `0001` fails loudly. Later schema changes are new revisions.

### Dates (§6.3)

- **D13** "after X" is the day after the anchor and "before X" the day before. An anchor on the wrong side of the entry, or more than 366 days away, is unresolved. "before exams" is unresolved, because the anchor only says when exams end.
- **D14** "last week", "last month", "next month", a bare month and a bare year are unresolved as fact dates. In questions they are ranges. "this/next/last weekend" is that Saturday.
- **D15** Times resolve only when unambiguous ("5pm", "17:30", "noon"). "at 5" stays empty.
- **D16** An event that happened with no time said keeps a null date. "Last seen" and meeting counts use its recording day and flag it (`date_is_recording_day`).
- **D17** Dates in slash form are day first.

### Rules

- **D18 Hedges.** Code downgrades a planned event containing might, maybe, probably or "inshallah if" to tentative. Other hedges are left to the prompt.
- **D19 Meetings.** Counts use current events with `event_type = meeting` and `modality = happened`. "Last seen" uses any event that happened with that person.
- **D20 Identity.** The trailing "h" rule applies to words of five or more letters ending in "ah". Two same-name people in one entry are both left unresolved. The context score adds relation, honorific, co-mention and place overlap (see D39).
- **D21 Search** reads committed entries only. A date filter matches the recording date or the date of a current event in that entry.
- **D22 Agent.** It can only pass dates and person ids that a tool returned for the same question. When an answer touches an open conflict, code appends both values.
- **D23 Deletion.** All suggestions of the entry are removed, and each live calendar event gets one delete suggestion. People left with no references are removed unless they have notes. A content-free `entry.deleted` audit row remains.
- **D24 Calendar.** Only `routers/suggestions.py` may import `services/calendar.py` (enforced by a test), and it refuses any suggestion that is not `approved`. Timed events last one hour.

### API and build status

- **D25 Built:** every endpoint in §9.
- **D26 File endpoints.** `GET /entries/{id}/audio` and `/image` were added to §9, because the review screen (§8) plays and shows the original.
- **D27 Input box.** In `agent` mode an intent classifier runs first. The only thing `/ask` can write is a proposed correction. The baseline modes only answer questions.
- **D28 Contracts.** Upload fields are `audio` and `image`.
- **D29 Phases.** §12 gives no phase for anchors, inbox, export, delete-all or entry editing. The 501 messages put anchors in P2 (dates need them) and the others in P3.
- **D30 Dependencies.** `rapidfuzz` is in the backend. Evaluation-only packages are in `requirements-dev.txt`.

### Deployment (P6)

- **D31 Hosting.** Render free web service (Docker, Singapore, root `backend/`, health check `/health`, deploys on push to main) and a Vercel project with root `frontend/`.
- **D32 Service account.** `GOOGLE_SERVICE_ACCOUNT_JSON` is always a file path. On Render it is the Secret File `/etc/secrets/service-account.json`, and the container runs as uid and gid 1000 so it can read it.
- **D33 Migrations.** The container runs `alembic upgrade head` only if `RUN_MIGRATIONS` is `true`. It is `false` by default, so a push cannot change the shared database by accident.
- **D34 Logs.** The database URL and its parts, the API keys and the calendar id are masked in every log line and traceback. SQL errors omit their parameters.
- **D35 Connections.** Each process uses at most 7 database connections, because the Supabase session pooler allows 15 in total.
- **D36 Deploy tooling.** `backend/scripts/deploy_render.py` and `deploy_vercel.py` make deploys repeatable. Vercel uploads come from a `git archive`, so ignored secret files in the working folder cannot be uploaded.

### Capture, identity, review (P2)

- **D37 Prompts.** `extract_v3` is the rules in `extract_v3_zero.md` plus the examples in `extract_v3_examples.jsonl`. The rules alone are the zero-shot baseline, so the two differ only by the examples. Extraction runs at temperature 0.
- **D38 A new relation is asked about (differs from §6.4 step 4).** A single exact-name candidate is auto-linked only if the entry states no telling relation, or one that person is known to have. "My cousin Hamza", when the only known Hamza has no recorded relation, is `unresolved`, because linking would silently merge two people (R5). Vague words (friend, yaar) and synonyms (uni, classmate) do not cause questions.
- **D39 Honorifics and context.** A new person is labelled as spoken ("Hamza bhai"), and the alias is still normalised. Honorific, relation, co-mention and place overlap only rank candidates at review. In a question, an honorific or disambiguator that fits exactly one person selects that person.
- **D40 Resolution at commit.** Names are resolved again at review and commit, because another entry may have created the person since extraction. "Confirm all" accepts auto links and new people, and refuses an unresolved name that a kept fact needs.
- **D41 Two same-name people in one entry.** A fact goes to the one whose words it contains. Otherwise its link is `shared` and the user says whose it is (`facts` in the decision). An `ignore` decision drops a name.
- **D42 Review edits.** An edit at review is also a new version, so history keeps what was extracted (R4). A person is learned from a decision: the alias, and the relation if none was known. Initials are never learned as aliases.
- **D43 Entry edits.** The model is called first, so a failure changes nothing. Unconfirmed proposals are replaced. Confirmed facts stay current until the edit is committed. The diff compares with what was extracted last time, so a user's earlier correction is not undone by unchanged text. Removed facts are retired at commit unless listed in `keep`.
- **D44 Roman Urdu dates.** `dates.py` translates weekday, relative and "ke baad / se pehle / tak" phrases before the rules run. "shaam 5 baje" is 17:00, "5 baje" stays empty.
- **D45 Setting an anchor** re-resolves facts still waiting for review. Confirmed facts only change through an edit.
- **D46 Provider calls.** One retry policy (exponential backoff, honouring the server's delay, none for an exhausted daily quota). Logged latency is the successful attempt, without waiting. A disk cache exists for evaluation only.
- **D47 Voice smoke test** uses offline TTS (`pyttsx3`, in `requirements-dev.txt`) and is never evaluation data.

### Commitments, conflicts, corrections, calendar (P3)

- **D48 Conflicts.** Two happened events each logged on their own day are two meetings, not a conflict. An open conflict follows a fact to its new version and closes when the values agree. Resolving with `edited` keeps the edited fact and retires the other.
- **D49 Corrections.** The LLM chooses only among facts code offered. Code rejects values not in the message and a stated old value that does not match, and resolves a corrected weekday beside the old date. An important date uses the field `month_day` with `{month, day, year}`. Applying is idempotent and refuses a fact changed since the proposal.
- **D50 Status updates at commit** are matched in code and only when one commitment is clearly meant. The source entry is kept in `audit_log`, for `completed_by_entry_id` and R9.
- **D51 Suggestions.** A changed fact makes its suggestion stale and adds an `update`, which creates the event if none was written yet. The event id derives from the fact's first version, so a fact can only have one event. Identical suggestions from two entries are offered once. A fact that stops qualifying offers a delete, except an event that has happened.
- **D52 Merge and split** repoint mentions and facts, then run conflict detection again.
- **D53 Delete everything** keeps the user row, clears anchor dates, and leaves content-free delete suggestions for live calendar events.

### Q&A agent (P4)

- **D54 Prompts.** `agent_v4` and `correct_v2`, at temperature 0. "That meeting" with several matches means the most recent one. Several equally likely commitments are asked about.
- **D55 `list_meetings`** can omit `person_id` and lists every event (meetings, visits, trips, occasions) with type and modality, so "is Sara coming" and "what is planned Friday" are SQL questions. `count_meetings` still counts only meetings that happened (D19). The profile tool also lists upcoming events.
- **D56 Code checks the answer.** A weekday beside a full date is rewritten from the calendar (R1). An answer that admits a missing part is `partial`, whether or not the model added the marker (R7).
- **D57 Logging.** One `calls` row per answer, `ask:<mode>:<route>:<tools in order>`, with total latency. Call rows are written by a background thread, so logging adds no round trip to a request.

### Screenshots (P5)

- **D58 Pipeline.** Review shows one pending `screenshot_item`. At commit, code makes the planned event and place from the confirmed fields of a poster, invitation or ticket. Recipes, notes and others get no event, so no suggestion. Later edits to the item or the event are copied to the other as new versions, and the link is `fields.event_id`.
- **D59 OCR baseline.** Tesseract is not installed here, so the baseline in §11 is RapidOCR (pip, ONNX, models in the wheel) + the same text LLM, reported under that name. Tesseract is used instead when present. It is selected with `SCREENSHOT_ENGINE=ocr` and is not in the deployed image.
- **D60 Printed dates and times.** A date range is its first day and a time range its start, with am/pm inferred from the end. Both are resolved forwards from the upload time. Images are identified by their bytes (PNG, JPEG, WebP, up to 10 MB).

### Datasets (D1)

- **D61 Gold first.** `eval/generate/` holds the hand-authored gold with the text under it. `build.py` derives dates, counts, last-seen and next occurrences with `goldcalc.py`, which shares no code with the app, and stops on any mismatch. The generated files are never edited.
- **D62 Dev.** The dev split is a ninth persona, so it cannot leak into the identity memory of the eight test personas. It is never scored.
- **D63 Clock.** The eval "now" is Monday 23 November 2026, 12:00 in Karachi. Entries fall between 20 October and 22 November 2026.
- **D64 Screenshots** carry an owner persona (for splitting verification) and an upload time (to resolve dates without a year). "Vague date phrases" counts relative and vague phrases, and the ones that must stay unresolved are reported separately.
- **D65 Agreement.** The 20% overlap is labelled blind on fixed categorical fields, and `eval/scripts/kappa.py` reports kappa per field and pooled.

### Evaluation (E1)

- **D66 Isolation.** Identity, Q&A and corrections run on gold memory, loaded through the app's own store, review and commit code by a simulated user. Extraction and dates run alone. Commitments and reminders run end to end with a fake calendar.
- **D67 Judge.** Fuzzy, partial and injection answers are graded by `gemini-3.1-flash-lite` with `eval/judge_prompt.md`, a different model from the system's. Everything else is checked in code.
- **D68 Daily quota (§4).** The free tier allows 500 requests a day per model. When `GEMINI_MODEL` has used its quota the app answers with `GEMINI_FALLBACK_MODEL` (`gemini-3.1-flash-lite`) and `calls` records which model answered. Evaluation switches the fallback off, so one set of numbers is one model.
- **D69 Partial runs.** A quota stop saves `incomplete` results: extraction compares both prompts on the same leading entries, and a partial Q&A baseline is not reported. Reruns resume from the cache. Numbers on the fallback model are saved as `interim_*`, reported apart and never as the shipped system's.
- **D70 No tuning on test.** Prompts and rules were not changed after seeing test results. Failures become planned fixes.
- **D71 Latency** in evaluation is provider plus tool time per request, without backoff waits, so a cached rerun reports the same numbers.

### Slides and guides

- **D72 Slides** are generated by `eval/slides/make_slides.py` from the saved runs, 10 slides. Each number says whether its run is complete, partial or interim, and the comparison includes the metrics where a baseline wins.
- **D73 Guides.** `docs/UNDERSTAND.md` quotes numbers for learning. `eval/results/results.md` is generated and wins where they differ.

### Keys, CI and quota (24 Nov 2026)

- **D74 Two Gemini keys, split by job.** `GEMINI_API_KEY` belongs to the deployed app and is the only Gemini key on Render. `GEMINI_EVAL_API_KEY` is used only by the evaluation harness (`evallib.common.setup` swaps it in and stops if it is missing); `deploy_render.py` never sends it. When one key's daily quota is gone, that workload waits for the reset. There is no rotation or failover between keys. The app's fallback model (D68) still applies within the app's own key.
- **D75 Deploys from GitHub Actions.** Vercel's Git connection is removed. `vercel.yml` deploys a `git archive` with the owner's token: production on push to `main`, a preview with a PR comment on pull requests from branches of this repository. Pull requests run `ci.yml` (pytest) or `frontend.yml` (install, lint if present, typecheck, build) by path. The teammate's pull requests are merged with a merge commit, not squashed. This fixes B1.
- **D76 Predictions apart from scores.** Every model output the evaluation needs is stored in `eval/predictions/<component>__<mode>__<model>.jsonl` (tracked in git), keyed by component, mode, item id, a hash of the item's input, the model and the prompt version (prompt names plus a hash of their text and, for the agent, of the tool declarations), never by the gold labels. Q&A, corrections, extraction and screenshots read it. Judge verdicts are stored too, keyed by the question, gold answer and answer. `rescore.py` regrades everything from the store and the provider cache and refuses any API request; a judged answer whose gold changed waits for the next daily run. Q&A predictions remember a hash of the gold memory they were asked of, so results.md reports answers asked on memory that has since changed. A code change does not invalidate predictions; a prompt change does. Moving the 86 agent answers, 31 judge verdicts and the extraction and screenshot outputs already paid for into the store cost no API calls. The old row cache (keyed by gold) is gone.
- **D77 Daily budget.** The evaluation counts its own Gemini requests per model and per Pacific day (retries included) and stops cleanly at `--budget` (default 450 of the 500 free), saving what it has. A real daily-quota error marks that model as used up until the reset. `run_eval.py daily` (and `resume_daily.ps1`) works in this order: Q&A on the agent, the two baselines, corrections, any other unfinished component, then latency re-timing. Results only count predictions on the shipped model; predictions on any other model are listed apart in results.md.
- **D78 Latency.** `/ask` now (a) runs the intent classifier at the same time as the agent's first model call, the agent waiting for the label before any tool, so a correction costs one unused model call; (b) runs the tool calls of one model turn at once on Postgres, each on its own read-only session, and runs again after the others any call refused because it needed an earlier result, so answers are those of one at a time; (c) remembers query embeddings in memory and computes them while the full-text query runs; (d) warms two database connections at startup. The tool limit stays at 5: no test question used more than 4 tools or 4 model calls. In the evaluation, Q&A latency is now wall-clock time minus backoff waits (D71 summed call times, which overlap no longer allows), and only answers produced by the current code count towards it; older answers keep their accuracy and are re-timed with leftover budget. Measured on the dev set before (n=4, two disturbed by provider 503s and a stall); the after run was not measured because the request cap was reached (see STATUS.md). Projected from recorded call timings, test-set p50 goes from 12.2 s to about 10.0 s and p95 from 35.3 s to about 28.4 s; the next daily run measures it.
- **D79 Keep-alive.** `.github/workflows/keepalive.yml` pings `/health` every 10 minutes from 08:00 to 23:00 Pakistan time until 30 November 2026, so the free Render instance does not sleep during the demo week.

### Review, merge and demo (24 Nov 2026)

- **D80 Preview CORS.** The API also accepts `https://recall-<hash>-mustafa-farazs-projects.vercel.app` (`FRONTEND_ORIGIN_REGEX`, matched in full), so Vercel previews of pull requests can call it. Other origins are still refused. Previews remain behind Vercel Deployment Protection.
- **D81 Presentation user.** The deployed API serves a dedicated user, `ea130841-cd95-56f6-88f8-b29d5718e765` ("[demo] Recall presentation"), created and reset only by `backend/scripts/demo_seed.py` and `demo_reset.py`. They refuse any user with another id or name. Its 10 committed entries are stored from hand-checked extractions through the app's own store, review and commit code (dates by code, names by the resolver, conflicts and suggestions by the commit service), so seeding makes no extraction call. The screenshot goes through the deployed API for real. `deploy_render.py` keeps Render's `DEMO_USER_ID` (and `FRONTEND_ORIGIN`) unless `--demo-user-id` (or `--frontend-origin`) is given, because `backend/.env` holds the development user. The earlier demo user's data is untouched.
- **D82 Merging the teammate's pull requests.** The PRs were reviewed (CI, a local production build against the live API, SPEC section 8 and the rules) and merged with merge commits, in stacked order, with production checked after each. Comments are on each PR; PR_REVIEW.md summarises them.

### All remaining work by AI, disclosed (25 Nov 2026)

- **D83 Labels verified by an independent AI annotator, not by people.** The gold was drafted by Claude (Claude Code). It is checked by a second model family, `openai/gpt-oss-120b` on Groq (`eval/scripts/ai_verify.py`, replies cached in `eval/.cache/annotator/`), never Gemini, which is the system under test. The instruction asked for a Llama model; Groq no longer serves a Llama chat model on our key, so the closest independent choice was used. Claude adjudicates every disagreement and every `audit_labels.py` flag by rereading the text and the rules; changes go into `eval/generate/` through `apply_verification`'s path and are logged in `eval/datasets/VERIFICATION_LOG.md`. On the 20% overlap the annotator labels blind and kappa is reported as inter-annotator agreement between two AI annotators. No person labelled anything.
- **D84 Transcription on public real speech.** 25 English (`en_us`) and 25 Urdu (`ur_pk`) clips from the Google FLEURS test split (CC BY 4.0), streamed by `eval/scripts/fetch_fleurs.py`, replace our own recordings, which were never made (the plan is archived in `eval/archive/recordings_not_used/`). No TTS or synthetic audio is used in any evaluation. Code-mixed Urdu/English is not evaluated in A3 (planned for A4).
- **D85 Latency on a fixed sample.** To finish on Friday, latency on the current code may be measured on a 30-question sample: question ids at positions i*100//30 in file order, chosen by position and never by result, stored in `eval/results/latency_sample.json`. Every report labels it as a sample. Accuracy always uses all 100 questions.
- **D86 Transcription scoring ignores diacritics; wrong-script output stays wrong.** FLEURS Urdu references carry diacritics (zer, pesh, shadd) that Whisper rarely writes, and the old normaliser turned each mark into a space, splitting the word. Diacritics (Unicode Mn) are now dropped before scoring, as Whisper's own normaliser does; this lowered Urdu WER from 80% to 66% (large-v3). It was fixed because it was a measurement bug, not to raise a number: Urdu clips that Whisper wrote in Hindi (Devanagari) script, because the app gives it no language hint, still count as wrong, and the report shows Urdu split by output script. Fix for A4: send `language=ur`.
- **D87 Ambiguous gold labels accept two readings; strict scores are reported too.** A strict re-examination of the 84 annotator disagreements (27 November) changed 3 event types and marked 8 labels ambiguous where the text supports two readings (3 event types, one of them also changed, and 5 dates including the p1-11.e2 audit flag). The source marks them with `also type=` / `also date=`; the extraction and date scorers accept either value and `results.md` prints strict rows (first reading only) beside them, because accepting a second reading can only raise a score. Every decision is in `eval/datasets/VERIFICATION_LOG.md`.

- **D88 Uploaded files go through one storage module (A4).** `services/storage.py` stores audio and screenshots in one of three places chosen by `STORAGE_BACKEND`: `local` (a folder, for development and Docker), `database` (the `stored_files` table, so files survive Render redeploys, which wipe its disk) or `supabase` (Supabase Storage over REST with the service key). Every reader (transcription, screenshot vision, file download, delete and privacy wipe) goes through it, and names are reduced to a bare file name, so a stored name can never reach outside the store. The deployed app uses `database`: the free Supabase Postgres has room for a demo's worth of files and needs no extra key.
- **D89 Accounts: email and password, a signed token, one user's data per token (A4).** `AUTH_SECRET` turns accounts on. Passwords are hashed with scrypt (stdlib, n=2^14) and sessions are HS256 tokens signed with `AUTH_SECRET` (stdlib `hmac`, 14 days), sent as a Bearer header (or `?token=` for file links opened in a new tab). Every data route already filtered by `current_user`, so isolation needed no route changes; tests check that one user cannot read another's entries. Login is throttled (10 tries a minute per email and client). Without `AUTH_SECRET` every request is `DEMO_USER_ID`, as in A3, so tests, the evaluation harness and local use need no sign-in. No third-party auth service: it would add a dependency and a second place where user data lives.
- **D90 Weekly reflection (F7) and reminders (F6) are facts from code, words from the model (A4).** Code collects the week's confirmed, current facts into sections (people met, promises made and kept, due, coming up, dates, wishes, places) and computes every count. The model (prompt `reflect_v1`) only words each section and must cite the fact refs it uses. A code check rejects a sentence that cites refs from another section or none, contains a number not in its facts, or uses an inference word (feelings, closeness, "seems"); a section with a rejected sentence falls back to a fixed template, and facts the model skipped are added back as template sentences, so every confirmed fact appears exactly once with its source. The reflection never says how anyone feels. Reminders are computed by code (overdue, due within 2 days, plans within 1 day, birthdays within 7 days) and stored once per fact, reason and date in `notifications`, so they never repeat; email is optional (SMTP) and only sends what is stored. Both run daily and weekly from a GitHub Actions cron that calls `/jobs/*` with a shared secret.
- **D91 The agent stays; RAG-only is not shipped (A4).** The proposal's rule (Table 7) keeps the agent if it matches or beats both baselines on accuracy and does not raise hallucination. On the 100-question test set the agent and RAG-only both answer 99%, SQL-only 81%; hallucination on unanswerable questions is 0% for all three, but unsupported claims in judged answers are 2.5% for the agent against 7.5% for RAG-only, citation precision is 0.904 against 0.895, and only the agent answers exact and temporal questions from code-computed dates rather than from retrieved text. RAG-only is faster at p50 (11.8 s against 15.7 s on the timing sample), which is the cost of keeping it, and it is reported. The A4 history tool (F4) adds a question type RAG-only cannot answer from current text.
- **D92 The API moved from Singapore to Oregon (A4, 6 December).** Gemini began refusing every request from the Render Singapore service ("User location is not supported", HTTP 400 FAILED_PRECONDITION); the last successful call there was on 29 November. A Render service cannot change region, so a new free service `recall-api-us` was created in Oregon with the same settings and the frontend, scheduled jobs and scripts were pointed at it. The old service is suspended, not deleted. Oregon adds network latency from Pakistan, which the production latency numbers include.
- **D93 A4 evaluation additions.** Retrieval is measured on its own (Recall@1/3/5/8 and MRR for vector-only, keyword-only and the shipped hybrid, on the 73 test questions that have gold entries, without the agent's filters). F7 is evaluated on every persona-week of the verified gold memory, template against model wording, with every metric computed by code (coverage, violations shown, model rejection rate by reason, fallback rate). Production latency and cost count only calls tied to entries of non-evaluation users, because the evaluation writes to the same `calls` table; calls with no entry are reported apart as mixed. People rate a fixed sample of Q&A answers and reflection sentences (eval/human_rating) and their agreement, and the judge's agreement with them, are reported as measured.
- **D94 A4 re-runs keep the A3 comparison (6 December).** The agent prompt changed to `agent_v5` (the F4 `fact_history` tool), so every stored Q&A answer is stale, and all three modes share that prompt. Asking all 300 again needs about 1,000 requests, two free days the deadline does not have. `run_eval.py qa --a4-agent-only` asks the shipped agent alone and saves `a4_qa_*.json`, reported in its own section of results.md, while the complete A3 run with its SQL-only and RAG-only baselines stays the main Q&A result. Reminders and screenshots are re-run in full. If the daily budget stops a run, the result says how far it got and nothing is filled in.
- **D95 Human evaluation reported with one rater (6 December).** The two rating sheets came back identical on all 60 verdicts, all 60 "unsupported" marks and a free-text comment, and the second was saved after the first, so they are not independent ratings. Reporting them as two raters would show perfect agreement that was never measured. `score_single_rater.py` reports Aleena's sheet (saved first) as one rater, with the LLM judge's agreement against her; no inter-rater kappa is claimed. The paper, the evaluation report and the AI card say so.
- **D96 Urdu and Hindi script are transliterated to Roman Urdu before extraction (7 December).** A pure Urdu voice note came back from Whisper in Urdu script and failed: the extractor quoted names and phrases in Latin letters, which are not in the text, so the span check rejected both attempts. Everything after transcription (extraction prompt and examples, span check, Roman Urdu date rules, full-text search) is built for English and Roman Urdu. So `services/romanise.py` sends any text with Urdu or Hindi script (at least 3 letters) to the model once (prompt `romanise_v1`: transliterate, never translate), and code checks the result: Latin letters only (at most 5% left in those scripts), a plausible length, and every number of the original still present. If it passes, the entry keeps the Roman Urdu text and the original goes to the audit log (`entry.romanised`); a voice entry keeps its audio. If it fails, the original is kept and the entry fails visibly as before. It runs on new entries, on **Try again** and on edits. Alternatives: sending `language=ur` to Whisper would still give Urdu script; making extraction, dates and search script-aware is a far larger change. Added after the A4 evaluation and not measured on a test set; the transliteration can misspell names, which identity resolution then asks about.

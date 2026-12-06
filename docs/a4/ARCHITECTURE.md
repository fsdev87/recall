# Recall architecture (A4)

The rules behind every box below are in [`SPEC.md`](../../SPEC.md) §2; each design choice has a numbered decision (D1–D93) at the end of that file.

## 1. System diagram

```mermaid
flowchart LR
  subgraph Browser
    UI[Next.js app on Vercel<br/>capture, review, ask, people,<br/>commitments, reflection, settings]
  end
  subgraph API["FastAPI on Render (Docker, Oregon)"]
    AUTH[auth: scrypt + signed token]
    ING[ingest pipeline]
    REV[review and commit]
    QA[Q&A agent<br/>read-only tools]
    COR[corrections and conflicts]
    REF[weekly reflection<br/>and reminders]
    CAL[calendar suggestions]
    ST[storage module]
  end
  subgraph Data["Supabase Postgres + pgvector"]
    DB[(facts, versions, people,<br/>entries + embeddings,<br/>stored_files, calls, audit)]
  end
  subgraph Models["Model providers"]
    W[Groq Whisper large-v3]
    G[Gemini 3.5 Flash Lite<br/>text, tools, vision]
    E[Gemini embedding 2]
  end
  GC[Google Calendar<br/>test calendar]
  GH[GitHub Actions cron]

  UI -- Bearer token --> AUTH --> ING & REV & QA & COR & REF & CAL
  ING --> ST --> DB
  ING --> W & G & E
  QA --> G & E
  REF --> G
  REV & COR & CAL & QA & REF --> DB
  CAL -- only after approval --> GC
  GH -- X-Jobs-Secret --> REF
```

A static version of the A3 diagram is in `docs/diagrams/architecture.png`; the fact life cycle (pending → confirmed → superseded) is in `docs/diagrams/fact_lifecycle.png`.

## 2. Components and responsibilities

| Component | Code | Responsibility | AI? |
|---|---|---|---|
| Frontend | `frontend/app`, `frontend/components` | screens of SPEC §8, sign-in gate, review UI, reminders box, reflection page | no |
| Auth | `services/auth.py`, `routers/auth.py`, `deps.py` | sign-up/sign-in, scrypt hashes, HS256 tokens, per-request user | no |
| Storage | `services/storage.py` | audio and images in a folder, the database or Supabase Storage | no |
| Transcription | `services/transcribe.py` | voice → text (Groq Whisper) | **yes** |
| Script conversion | `services/romanise.py`, `prompts/romanise_v1.md` | Urdu or Hindi script → Roman Urdu before extraction, checked by code (D96) | **yes** |
| Extraction | `services/extract.py`, `prompts/extract_v3_*` | text → people, events, commitments, wishes, dates, places, status updates, each with its source span | **yes** |
| Date resolution | `services/dates.py` | "last Tuesday", "after exams", "kal" → exact dates against the recording time and the user's anchors | no |
| Identity | `services/identity.py`, `services/identity_hint.py` | aliases, honorifics, fuzzy names, same-name people; optional checked model hint (F3) | rules; hint **yes** |
| Review and commit | `services/review.py`, `services/changes.py` | pending → confirmed, conflicts, calendar suggestions, status updates | no |
| Screenshots | `services/vision.py`, `services/screenshots.py` | image → category, title, date and time text, venue | **yes** |
| Q&A agent | `services/agent.py`, `services/conversation.py`, `prompts/agent_v5.md` | routes a question to SQL tools or hybrid search, writes a cited answer | **yes** (wording, tool choice) |
| Search | `services/search.py`, `services/embed.py` | pgvector cosine + Postgres full text, fused by reciprocal rank fusion | embeddings **yes** |
| Corrections | `services/corrections.py`, `prompts/correct_v2.md` | conversational corrections and "done" matching; proposals the user approves | **yes** (parsing) |
| Reflection | `services/reflection.py`, `prompts/reflect_v1.md` | weekly summary: facts and counts by code, wording by model, sentence checks, template fallback | **yes** (wording only) |
| Notifications | `services/notifications.py`, `services/mailer.py` | due/overdue/soon/birthday reminders stored once; optional email | no |
| Calendar | `services/calendar.py`, `services/suggestions.py` | approved suggestions → Google Calendar | no |
| Privacy | `services/privacy.py`, `services/deletion.py` | export, delete all, real deletion of an entry's facts | no |
| Call log | `services/calls.py` | one `calls` row per model/tool call: latency, tokens, cost, ok, error type | no |

## 3. AI versus deterministic work

| Task | Done by | Why |
|---|---|---|
| Speech to text | Whisper | unstructured audio |
| Urdu or Hindi script → Roman Urdu | Gemini, then checked by code (letters, length, numbers) | transliteration needs a language model; the checks catch a changed text |
| Finding facts in text | Gemini, structured output, few-shot | informal English and Roman Urdu |
| Is each fact grounded in the text? | code (span must appear in the entry) | stop invented facts |
| Turning "last Tuesday" into a date | code | models miscalculate dates (R1) |
| Who "Hamza" is | code rules; model only as a hint the user may ignore | no silent merges (R5) |
| Counting meetings, last seen, next birthday, overdue | code (SQL tools) | exact answers |
| Choosing tools and wording an answer | Gemini function calling | flexible questions |
| Which entries match a fuzzy question | embeddings + full text | meaning and exact words |
| Reading a poster | Gemini vision | images |
| Weekly reflection facts and counts | code | no invented numbers |
| Weekly reflection wording | Gemini, then checked by code | readable text, never inference |
| Writing to the calendar, changing a fact | code, after the user approves | R3, R2 |

## 4. Data model

Every fact table (`events`, `places`, `commitments`, `wishes`, `important_dates`, `screenshot_items`) has `user_id`, `entry_id`, `source_span`, `status` (pending, confirmed, rejected, superseded), `version`, `supersedes_id` and `change_reason`. A correction is a new row that supersedes the old one, so history is never lost (R4) and the F4 history tool can return the original. Other tables: `users`, `user_anchors`, `entries` (+ `embedding vector(768)`, generated `tsv`), `entry_revisions`, `people`, `person_aliases`, `mentions`, `event_people`, `conflicts`, `calendar_suggestions`, `pending_corrections`, `audit_log`, `calls`, and in A4 `stored_files`, `reflections`, `notifications`. Full column lists: SPEC §5. Migrations: `backend/migrations/versions/0001_v2_initial.py`, `0002_a4.py`.

## 5. Request flows

**Capture → memory.** Upload → stored by `storage` → Whisper (voice) or vision (screenshot) → Urdu or Hindi script converted to Roman Urdu and checked (D96) → extraction → spans checked → dates resolved by code → names resolved by rules → entry `review`. The user confirms on the review page → facts `confirmed`, conflicts detected, calendar suggestions created, status updates proposed. A failure leaves the entry `failed` with **Try again** (B4).

**Question → answer.** `/ask` → intent (question or correction) → agent with read-only tools (at most 5 calls): `resolve_person`, `resolve_time_range`, SQL tools, `search_entries`, `fact_history` → answer; code drops citations not returned by tools and replaces an answer with no valid citation by "I don't know based on your entries."

**Weekly reflection.** GitHub Actions cron (Monday 03:30 UTC) → `/jobs/weekly-reflections` → for each user with email on: collect the week's confirmed facts → model words each section → code checks each sentence → template where a rule is broken → stored, optionally emailed.

## 6. Deployment

Vercel (frontend, deployed by `.github/workflows/vercel.yml`), Render free plan in Oregon (API, auto-deploys `main`), Supabase (Postgres + pgvector), Google Calendar (service account, one test calendar), GitHub Actions (CI, Docker smoke test, keep-alive, scheduled jobs). Locally, `docker compose up` runs all three tiers with its own Postgres. See [`RUNBOOK.md`](RUNBOOK.md).

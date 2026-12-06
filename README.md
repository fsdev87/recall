# Recall

A personal memory assistant. Capture a moment by voice or text, review what Recall extracted, then
ask questions and get answers that cite your original entries.

**[SPEC.md](SPEC.md) is the source of truth**, including its Decisions section.
To understand the project start with [docs/UNDERSTAND.md](docs/UNDERSTAND.md), then
[docs/CODE_TOUR.md](docs/CODE_TOUR.md). Where things stand: [STATUS.md](STATUS.md).

```
voice / text / screenshot -> extraction (LLM proposes) -> code resolves dates and identities
    -> pending facts -> user reviews and commits -> confirmed memory
        -> question agent (read-only SQL tools or hybrid search)
        -> calendar suggestions -> user approves -> Google Calendar
```

**AI proposes, code decides, the user confirms.**

## Live

| | URL |
|---|---|
| Frontend | https://recall-six-pearl.vercel.app |
| API | https://recall-api-us.onrender.com ([health](https://recall-api-us.onrender.com/health), [docs](https://recall-api-us.onrender.com/docs)) |

The API sleeps when idle, so the first request can take about a minute. Create an account on the sign-in
page (A4). Redeploy and configuration steps are in [DEPLOYMENT.md](DEPLOYMENT.md) and
[docs/a4/RUNBOOK.md](docs/a4/RUNBOOK.md).

## A4 documents

| document | |
|---|---|
| [Product requirements](docs/a4/PRD.md) | users, features, acceptance criteria |
| [Architecture](docs/a4/ARCHITECTURE.md) | diagram, components, AI vs code, data model |
| [AI card](docs/a4/AI_CARD.md) | every AI component: model, data, results, risks, safeguards |
| [Product evaluation report](docs/a4/EVALUATION_REPORT.md) | functional tests, AI evaluation, latency, cost, safety |
| [API reference](docs/a4/API.md) + [openapi.json](docs/a4/openapi.json) | generated from the code |
| [User guide](docs/a4/USER_GUIDE.md), [runbook](docs/a4/RUNBOOK.md) | using and operating Recall |
| [Demo paper](docs/a4/paper/) | LaTeX source and PDF |
| [Investor pitch](docs/a4/pitch/) | 10 slides and a Lean Canvas appendix (.pptx, .pdf) |
| [Demo script](docs/DEMO.md), [viva split](docs/VIVA_SPLIT.md) | live demo with two failure cases; who explains what |
| [Feedback traceability](docs/a4/FEEDBACK_TRACEABILITY.md) | every point of the approval emails and where it is handled |
| [AI tool declaration (A4)](docs/a4/AI_TOOL_DECLARATION.md), [self-evaluation](docs/a4/SELF_EVALUATION.md) | to be signed by both members |

## Status

Every endpoint in SPEC section 9 is built: capture (voice, text, screenshot), review and commit,
questions and corrections, commitments, conflicts, calendar approvals, people, export and delete.
A4 added accounts, durable file storage, the weekly reflection (F7), reminder notifications (F6),
AI identity hints (F3), "what did I originally say" questions (F4), more screenshot categories (F5),
richer person profiles (F8), better "done" matching (F9), retry for failed entries and Docker Compose.

Only confirmed facts are used for answers and profiles.

## Layout

| path | contents |
|---|---|
| `backend/` | FastAPI, SQLAlchemy, Alembic, tests |
| `frontend/` | Next.js app and a typed API client (`lib/api.ts`) |
| `eval/` | datasets, evaluation harness, results, slides |
| `docs/` | the guide, the code tour, project documents |

## Configuration

You need Python 3.11+, Node 20.9+, a Supabase project, and Groq and Gemini API keys.

From the repo root, copy the example file and fill it in:

```bash
cp .env.example .env
```

The backend also reads `backend/.env`, which takes precedence over the root file. Docker Compose reads
only the root `.env`. Alembic uses the same settings, so `alembic` commands act on that real database.

- `DATABASE_URL`: use Supabase's **Session pooler** string. The direct connection is IPv6-only.
  URL-encode special characters in the password.
- `DEMO_USER_ID`: set it before the first migration, which seeds that user.
- `APP_TIMEZONE`: the clock used for "today" and "last Tuesday" (default `Asia/Karachi`).
- `EMBEDDING_MODEL`: defaults to `gemini-embedding-2` at 768 dimensions, because `text-embedding-004`
  was shut down on 14 January 2026. Re-embed existing entries if you change it.

## Backend

Use a virtual environment:

```bash
cd backend
python -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload
```

The API is at http://localhost:8000 and its interactive docs are at http://localhost:8000/docs.

Try it without a microphone (bash):

```bash
curl -X POST localhost:8000/entries/text -H "content-type: application/json" \
  -d '{"text":"I met Ali bhai last Tuesday. I will send him the notes by Friday."}'

curl -X POST localhost:8000/ask -H "content-type: application/json" \
  -d '{"text":"When did I last see Ali?"}'
```

### Docker

Run from the repo root. Compose starts its own Postgres with pgvector, applies the migrations and
serves the frontend on http://localhost:3000 and the API on http://localhost:8000 (change them with
`FRONTEND_PORT` and `BACKEND_PORT`). Put at least `GROQ_API_KEY` and `GEMINI_API_KEY` in `.env`.

```bash
cp .env.example .env
docker compose up --build
```

Without `AUTH_SECRET` the app is single-user; `AUTH_SECRET=some-long-secret docker compose up` turns
sign-in on. `docker compose down -v` deletes the local database.

## Frontend

```bash
cd frontend
npm install
npm run dev
```

It runs at http://localhost:3000. To point it at another API, put `NEXT_PUBLIC_API_URL=...` in
`frontend/.env.local`. For a deployed frontend, also set `FRONTEND_ORIGIN` on the backend.

`lib/api.ts` has a helper for every endpoint in SPEC section 9. Helpers for endpoints that are not
built throw an `ApiError` with `notBuilt === true`.

## Google Calendar

1. In Google Cloud, enable the Calendar API, create a service account and download a JSON key.
2. Save it somewhere git-ignored, such as `secrets/service-account.json` (all stray JSON is ignored).
   Set `GOOGLE_SERVICE_ACCOUNT_JSON` to its path, relative to the repo root.
3. Share the test calendar with the service account's email, with "Make changes to events".
4. Set `GOOGLE_CALENDAR_ID` to that calendar's id.

Recall never writes to the calendar by itself. `services/calendar.py` may only be called from the
suggestion approve endpoint.

## Migrations

Run in `backend/`:

```bash
alembic upgrade head                              # apply
alembic revision --autogenerate -m "describe it"  # create after editing app/models.py
alembic downgrade -1                              # undo the last one
```

There is one initial revision, `0001_v2`. Add new revisions rather than editing it. A database still
on v1's `0001` has to be emptied first. A new table also needs
`ALTER TABLE <name> ENABLE ROW LEVEL SECURITY`, otherwise Supabase exposes it through its REST API.

## Demo data

```bash
cd backend && python scripts/seed.py
```

Seeds 12 entries through the API and checks the results. `--reset` replaces an earlier seed and
deletes nothing else. `python scripts/smoke_voice.py` tests the voice endpoint
(`pip install -r requirements-dev.txt` first).

## Tests and eval

```bash
cd backend && pytest
```

Tests need no keys or database. They use in-memory SQLite and never read the credentials in `.env`.
One of them fails if the routes drift from SPEC section 9, and another if anything other than the
suggestions router imports the calendar. `scripts/verify_*.py` and `scripts/e2e_live.py` are the live checks.

Evaluation, from the repo root (`pip install -r backend/requirements-dev.txt` first). It uses
`GEMINI_EVAL_API_KEY` in `backend/.env`, never the app's key:

```powershell
powershell -ExecutionPolicy Bypass -File eval/scripts/resume_daily.ps1   # once a day after 13:00 PKT
python eval/scripts/rescore.py                                         # after fixing labels: no API calls
python eval/scripts/functional_pass_rate.py
```

- Results: [eval/results/results.md](eval/results/results.md) and `failures_<component>.csv`.
- Datasets (AI-made, AI-checked, no human labels): [eval/datasets/README.md](eval/datasets/README.md), the gold
  checklist [VERIFY.md](eval/datasets/VERIFY.md) and [VERIFICATION_LOG.md](eval/datasets/VERIFICATION_LOG.md).
- Every model output is stored in `eval/predictions/` apart from its score, and each run stops at 450
  requests per model per day ([BLOCKERS.md](BLOCKERS.md), B2). Commit that folder after each run.
- Transcription uses public FLEURS clips: `python eval/scripts/fetch_fleurs.py` fetches them.

## Entry status

| status | meaning |
|---|---|
| `processing` | transcribing or extracting |
| `review` | candidates saved as `pending`, waiting for the user |
| `committed` | reviewed, part of memory |
| `failed` | silence, a provider error, or invalid extraction after one retry (raw output is in `audit_log`) |

Every model and tool call is a row in `calls` (model, prompt version, latency, tokens, cost). To change
a prompt, add a new file in `app/prompts/` and update `PROMPT_VERSION` in the matching service.

## Limitations

- Anyone can sign up on the deployed app and spend the free model quota; close sign-up with
  `ALLOW_SIGNUP=false` after the demo.
- Gemini refuses Render's Singapore region, so the API runs in Oregon (D92), which adds latency from
  Pakistan.
- Pure Urdu speech is transcribed in Urdu (sometimes Hindi) script; since D96 it is converted to Roman Urdu before extraction, which is checked by code but not yet measured on a test set.
- Date phrases are understood in English, plus `aaj`, `kal` and `parson`.

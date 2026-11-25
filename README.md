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
| API | https://recall-api-ojmv.onrender.com ([health](https://recall-api-ojmv.onrender.com/health), [docs](https://recall-api-ojmv.onrender.com/docs)) |

The API sleeps when idle, so the first request can take about a minute. Redeploy and configuration
steps are in [DEPLOYMENT.md](DEPLOYMENT.md). There is no login yet: use synthetic data only.

## Status

Every endpoint in SPEC section 9 is built: capture (voice, text, screenshot), review and commit,
questions and corrections, commitments, conflicts, calendar approvals, people, export and delete.

Only confirmed facts are used for answers and profiles.

## Layout

| path | contents |
|---|---|
| `backend/` | FastAPI, SQLAlchemy, Alembic, tests |
| `frontend/` | Next.js skeleton and a typed API client (`lib/api.ts`) |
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

Run from the repo root. Migrations are a separate step.

```bash
docker compose build
docker compose run --rm backend alembic upgrade head
docker compose up
```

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

- **No auth in A3.** There is one demo user, so anyone who can reach the API can read and delete
  everything, including on the deployed URL. Use synthetic data only.
- Uploads live on local disk, which Render wipes on each deploy (Supabase Storage is A4).
- Date phrases are understood in English, plus `aaj`, `kal` and `parson`.

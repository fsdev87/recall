# Recall

A personal memory assistant. Record a voice note, and Recall remembers the people, places, events,
promises, wishes and birthdays in it, then answers questions with citations to the original entries.

```
voice note -> Groq Whisper -> Gemini extraction (validated) -> code resolves dates and people
           -> Postgres + pgvector -> question agent (SQL tools or hybrid search)
                                  -> Google Calendar (birthdays, dated promises)
```

**The AI only proposes structured facts.** The model returns date *phrases* ("last Tuesday"). Code
resolves them against the entry's `recorded_at`, and does all counting, last-seen, birthday arithmetic
and calendar calls.

## Layout

| path | contents |
|---|---|
| `backend/` | FastAPI, SQLAlchemy, Alembic, tests |
| `frontend/` | Next.js skeleton and a typed API client (`lib/api.ts`) |
| `eval/` | dataset formats and runner skeleton |
| `docs/` | project documents |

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
  -d '{"question":"When did I last see Ali?"}'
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

## Google Calendar (optional)

1. In Google Cloud, enable the Calendar API, create a service account and download a JSON key.
2. Save it as `secrets/service-account.json` (git-ignored) and set
   `GOOGLE_SERVICE_ACCOUNT_JSON=secrets/service-account.json`.
3. Share your calendar with the service account's email, with "Make changes to events".
4. Set `GOOGLE_CALENDAR_ID` to that calendar's id.

Birthdays repeat yearly and promises with a due date become all-day events. Deleting an entry deletes
its events. Without this configuration calendar sync is skipped.

## Migrations

Run in `backend/`:

```bash
alembic upgrade head                              # apply
alembic revision --autogenerate -m "describe it"  # create after editing app/models.py
alembic downgrade -1                              # undo the last one
```

A new table also needs `ALTER TABLE <name> ENABLE ROW LEVEL SECURITY` in its migration, otherwise
Supabase exposes it through its public REST API.

## Tests and eval

```bash
cd backend && pytest
```

Tests need no keys or database. They use in-memory SQLite and never read the credentials in `.env`.

```bash
python eval/scripts/run_eval.py all --validate
```

The eval metrics are not implemented yet. See `eval/datasets/README.md` for the formats.

## API

| method | path | body |
|---|---|---|
| GET | `/health` | |
| POST | `/entries` | multipart: `audio` (25 MB max), optional `recorded_at` |
| POST | `/entries/text` | `{text, recorded_at?}` |
| GET | `/entries`, `/entries/{id}` | |
| DELETE | `/entries/{id}` | |
| POST | `/ask` | `{question}` |
| GET | `/people`, `/people/{id}` | |

`POST /entries` is synchronous and returns the entry with its facts. Check its `status`:

| status | meaning |
|---|---|
| `pending` | still processing |
| `done` | facts saved |
| `needs_review` | invalid extraction after one retry, an unresolvable birthday, or silence |
| `failed` | a provider or database error. The audio and any transcript are kept; see the server log |

Every model, tool and calendar call is a row in the `calls` table (model, prompt version, latency,
tokens, cost). To change a prompt, add a new file such as `app/prompts/extract_v2.md` and update
`PROMPT_VERSION` in the matching service.

## Limitations

- **No auth.** There is one demo user, so anyone who can reach the API can read and delete everything.
  Don't expose it publicly with real notes.
- People match by exact alias only: "Ali" and "Ali Raza" are different people.
- There is no endpoint to mark a promise done.
- A person's relation ("my sister") is extracted but not stored, as the schema has no column for it.
- Date phrases are understood in English, plus `aaj`, `kal` and `parson`. Anything vague ("before Eid",
  "in March") is stored as a phrase with no date.

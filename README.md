# Recall

A personal memory assistant. Capture a moment by voice, text or screenshot, check what Recall
understood, then ask questions and get answers that cite your own entries.

**Live app:** https://recall-six-pearl.vercel.app · **API docs:** https://recall-api-us.onrender.com/docs

The API sleeps when idle, so the first request can take about a minute.

## How it works

```
voice / text / screenshot -> a model proposes facts -> code resolves dates and people
    -> you review and confirm -> confirmed memory
        -> questions answered from that memory, with sources
        -> calendar suggestions, written only after you approve them
```

Nothing becomes part of your memory until you confirm it.

## Features

- Voice, text and screenshot capture, including Urdu and Roman Urdu
- Review and edit every extracted fact before it is saved
- Questions and corrections in plain language
- Commitments, reminders, important dates and conflicting facts
- People profiles, a timeline and a weekly reflection
- Google Calendar suggestions, data export and deletion

## Stack

| part | built with |
|---|---|
| `frontend/` | Next.js, React, TypeScript, Tailwind CSS |
| `backend/` | FastAPI, SQLAlchemy, Alembic, PostgreSQL with pgvector |
| models | Gemini for extraction, questions and embeddings; Whisper on Groq for speech |

## Run it

With Docker, which starts its own database:

```bash
cp .env.example .env    # add GROQ_API_KEY and GEMINI_API_KEY
docker compose up --build
```

The app is at http://localhost:3000 and the API at http://localhost:8000. Set `AUTH_SECRET` to turn on
accounts.

Without Docker you need Python 3.11+, Node 20.9+ and a PostgreSQL database with pgvector
(`DATABASE_URL` in `.env`):

```bash
cd backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload
```

```bash
cd frontend
npm install
npm run dev
```

`.env.example` describes every setting, including Google Calendar and email.

## Tests

```bash
cd backend && pytest
```

They need no keys or database.

## Deployment

The web app deploys to Vercel from GitHub Actions on every push to `main`. The API runs on Render
from `render.yaml`. Set `RUN_MIGRATIONS=true` only for a deploy that ships a new migration.

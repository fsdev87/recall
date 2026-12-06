# Recall operations runbook

How to run, deploy, check and repair Recall. Hosting details and configuration are in [`DEPLOYMENT.md`](../../DEPLOYMENT.md); this page is the step-by-step part.

## Run locally with Docker (everything, no cloud database)

Needs Docker Desktop. From the repository root:

```bash
cp .env.example .env        # add GROQ_API_KEY and GEMINI_API_KEY at least
docker compose up --build
```

- Frontend: http://localhost:3000, API: http://localhost:8000/docs (ports: `FRONTEND_PORT`, `BACKEND_PORT`).
- Compose starts its own Postgres with pgvector and applies the migrations (`RUN_MIGRATIONS=true`).
- Without `AUTH_SECRET` the app is single-user (no sign-in). To try accounts: `AUTH_SECRET=anything-long docker compose up`.
- Stop: `docker compose down` (add `-v` to delete the local database).

## Run locally without Docker

See README "Backend" and "Frontend": `uvicorn app.main:app --reload` in `backend/`, `npm run dev` in `frontend/`.

## Deploy

| what | how |
|---|---|
| backend change | merge to `main`: Render (`recall-api-us`, Oregon) deploys itself, after `/health` passes |
| frontend change | merge to `main`: `.github/workflows/vercel.yml` deploys to production |
| new Render variable or secret | add it to `backend/.env` (shared) or `deploy.env` (Render-only), then `python scripts/deploy_render.py deploy` from `backend/` |
| new migration | commit it; then `python -m alembic upgrade head` from `backend/` against the live `DATABASE_URL` **before** merging the code that needs it (Render runs with `RUN_MIGRATIONS=false`) |

## Check that production works

```bash
curl https://recall-api-us.onrender.com/health          # {"status":"ok"}; the first call can take a minute
python scripts/e2e_live.py                               # from backend/: full flow as the demo user
python scripts/demo_reset.py                             # rebuild the presentation data, 12 checks
```

`e2e_live.py` and `demo_reset.py` sign in with `DEMO_EMAIL` / `DEMO_PASSWORD` from `deploy.env`.

## Scheduled jobs

`.github/workflows/jobs.yml` runs daily (reminders, 03:00 UTC) and on Mondays (weekly reflections, 03:30 UTC), and can be started by hand: GitHub > Actions > jobs > Run workflow. It needs the repository secret `JOBS_SECRET` equal to Render's `JOBS_SECRET`. Email is sent only if `SMTP_*` and `MAIL_FROM` are set on Render.

## When something breaks

| symptom | likely cause | fix |
|---|---|---|
| every request slow for a minute | free instance asleep | wait; keepalive pings 08:00–23:00 PKT |
| entries end `failed`, Render log shows `User location is not supported` | Gemini refuses the server's region | the service must run in a supported region (D92: Oregon) |
| entries end `failed`, log shows `429` / quota | the app key's 500 free daily requests used up | wait for the reset (13:00 PKT) or press **Try again** later; the fallback model answers meanwhile |
| 401 everywhere in the browser | token expired (14 days) or `AUTH_SECRET` changed | sign in again |
| CORS error in the browser console | `FRONTEND_ORIGIN` on Render does not match the site URL | `python scripts/deploy_render.py deploy --frontend-origin https://...` |
| uploads 404 after a deploy | `STORAGE_BACKEND` is `local` on Render | set `STORAGE_BACKEND=database` in `deploy.env`, redeploy |
| scheduled job fails with 403 | `JOBS_SECRET` differs between GitHub and Render | set both to the same value |

Render logs: dashboard > recall-api-us > Logs. Every model call is also a row in the `calls` table (kind, latency, cost, ok, error type; never the text).

## Data and privacy operations

- A user can export or delete their data in Settings.
- Never run `alembic downgrade` or drop tables on the live database.
- Evaluation persona users are named `[test persona] …`; `eval/scripts/run_eval.py` creates and removes only those.
- Rotate a secret: change it in `deploy.env` (or `backend/.env`), run `deploy_render.py deploy`; changing `AUTH_SECRET` signs everyone out.

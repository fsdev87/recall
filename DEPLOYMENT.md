# Deployment

| part | host | URL |
|---|---|---|
| API | Render (Docker, free plan, **Oregon** since 6 Dec 2026 (D92), root `backend/`) | https://recall-api-us.onrender.com |
| Frontend | Vercel (Hobby, root `frontend/`, deployed by GitHub Actions) | https://recall-six-pearl.vercel.app |
| Database | Supabase Postgres + pgvector (Singapore) | configured through `DATABASE_URL` |

API docs: https://recall-api-us.onrender.com/docs

## Accounts (A4)

Since A4 the deployed API has accounts (D89): every data route needs a token from `/auth/login` or
`/auth/signup`, and each account sees only its own data. Anyone can still sign up (`ALLOW_SIGNUP`), so
the free model quota can be spent by strangers; set `ALLOW_SIGNUP=false` in `deploy.env` and redeploy to
close sign-up after the demo. The presentation user signs in with `DEMO_EMAIL` / `DEMO_PASSWORD` from
`deploy.env` (set by `scripts/demo_reset.py`). To take the API offline, use "Suspend service" in Render.

**Region.** Gemini refuses requests from Render's Singapore region ("User location is not supported"),
so the API runs in Oregon as `recall-api-us`. The old Singapore service `recall-api` is suspended.

## How deploys happen

Mustafa works on `main`. Aleena works on feature branches and opens pull requests into `main`; Mustafa
reviews and merges them. **Merge her pull requests with "Create a merge commit", not "Squash and merge"**,
so her commits keep her name and the history shows what each pull request brought in.

| event | what runs (`.github/workflows/`) |
|---|---|
| pull request touching `backend/` | `ci.yml`: `pytest` on Python 3.11 |
| pull request touching `frontend/` | `frontend.yml`: `npm ci`, lint (once `package.json` has a `lint` script), typecheck, `npm run build` |
| pull request touching `frontend/`, from a branch of this repository | `vercel.yml`: a Vercel **preview** deploy, and a comment on the pull request with its URL (updated on every push) |
| push to `main` touching `backend/` | `ci.yml`, and **Render** deploys by itself. It waits for `/health` before switching traffic, so a build that won't start leaves the previous version live |
| push to `main` touching `frontend/` | `frontend.yml`, and `vercel.yml` deploys to **production** (https://recall-six-pearl.vercel.app) |

Vercel's own Git connection is **switched off** (the project is disconnected from the repository). The
Hobby plan refuses deployments of private-repository commits whose author isn't the account owner, which
blocked every frontend commit (B1). The workflow deploys a `git archive` of the commit, with no `.git`
folder, using the account owner's token, so who wrote the commit no longer matters. Pull requests from
forks get no secrets and are not deployed.

The workflow uses three repository secrets, `VERCEL_TOKEN`, `VERCEL_ORG_ID` and `VERCEL_PROJECT_ID`. They
were set, and the Git connection was removed, by:

```bash
python scripts/deploy_vercel.py ci
```

Run it again if the Vercel token changes. To check a run: GitHub > Actions, or `gh run list`.

### Keeping the free API awake

Render's free instance sleeps after 15 minutes without traffic and takes about a minute to wake.
`.github/workflows/keepalive.yml` pings `/health` every 10 minutes from 08:00 to 23:00 Pakistan time, until
15 January 2027 (delete the file after the A4 demo). GitHub can start scheduled runs a few minutes
late. On start the API also opens two database connections in the background, so the first question
after a wake-up does not pay for them.

## Redeploy by hand

Both scripts read their token from the git-ignored `deploy.env` in the repo root and mask secrets in
their output. Run them from `backend/` with the virtual environment active.

API (also re-sends every variable in `backend/.env` and the service account secret file):

```bash
python scripts/deploy_render.py deploy
```

```bash
python scripts/deploy_render.py status
```

Frontend, if a workflow run failed (deploys what is committed on `origin/main` to production):

```bash
python scripts/deploy_vercel.py deploy
```

```bash
python scripts/deploy_vercel.py status
```

Do not run `vercel deploy` in the working folder. It uploads the files that are there, which includes
`deploy.env` and the service account key. The script uploads a `git archive` instead.

You can also use the dashboards: Render > recall-api > Manual Deploy, or Vercel > recall >
Deployments > Redeploy.

## Configuration

Render variables:

| variable | value on Render |
|---|---|
| `DATABASE_URL`, `GROQ_API_KEY`, `GEMINI_API_KEY`, `GOOGLE_CALENDAR_ID` | copied from `backend/.env` |
| `WHISPER_MODEL`, `GEMINI_MODEL`, `EMBEDDING_MODEL`, `APP_TIMEZONE` | copied from `backend/.env` |
| `GOOGLE_SERVICE_ACCOUNT_JSON` | `/etc/secrets/service-account.json`, the path of the Secret File |
| `FRONTEND_ORIGIN` | the Vercel production URL |
| `RUN_MIGRATIONS` | `false` |
| `DEMO_USER_ID` | **the presentation user** (D81), not the one in `backend/.env`. `deploy_render.py` keeps Render's value unless `--demo-user-id` is given. To serve the development user again: `python scripts/deploy_render.py deploy --demo-user-id <id from backend/.env>` |
| `GEMINI_EVAL_API_KEY` | **never sent**: `deploy_render.py` leaves it out. It is the evaluation's own key and stays in `backend/.env` on the laptop (D74) |
| `AUTH_SECRET`, `JOBS_SECRET`, `STORAGE_BACKEND` (`database`), optional `ALLOW_SIGNUP`, `SMTP_*`, `MAIL_FROM`, `SUPABASE_*` | **from `deploy.env`**, not `backend/.env`, so local runs, tests and the evaluation keep accounts off (`RENDER_ONLY` in `deploy_render.py`) |
| `GEMINI_FALLBACK_MODEL` | unset, so the default `gemini-3.1-flash-lite`: it answers only when the main model's 500 free daily requests are used up |

Vercel variable: `NEXT_PUBLIC_API_URL` (production and preview) is the Render URL. Next.js builds it
into the bundle, so redeploy after changing it.

If the frontend's URL changes:

```bash
python scripts/deploy_render.py deploy --frontend-origin https://NEW-URL
```

If the API's URL changes:

```bash
python scripts/deploy_vercel.py setup --api-url https://NEW-URL
```

```bash
python scripts/deploy_vercel.py deploy
```

Vercel preview URLs are not in `FRONTEND_ORIGIN`, so their API calls are refused by CORS. Add one,
comma-separated, if you need it.

## Migrations

The container migrates only when `RUN_MIGRATIONS` is `true`, and only ever upwards.

1. Commit a new revision in `backend/migrations/versions/`. Never edit an applied revision (`0001_v2`, `0002_a4`).
2. Set `RUN_MIGRATIONS=true` in the Render dashboard and let it deploy.
3. Set it back to `false`.

## Free-plan behaviour

- The API sleeps after 15 idle minutes, and the next request can take about a minute. Open `/health`
  before a demo.
- Render's free instance hours are shared by every free service in the workspace.
- Uploaded audio and images are stored in Postgres (`STORAGE_BACKEND=database`, D88), so they survive
  deploys and restarts. `supabase` (Supabase Storage) works too once `SUPABASE_URL` and
  `SUPABASE_SERVICE_KEY` are in `deploy.env`.
- Scheduled reminders and weekly reflections run from `.github/workflows/jobs.yml` (GitHub Actions cron),
  which calls `/jobs/*` with the repository secret `JOBS_SECRET`. Render's free plan has no cron.

## Check the container locally

```bash
docker build -t recall-api:local backend
```

```bash
docker run -d --name recall-api-smoke -p 127.0.0.1:18080:10000 -e PORT=10000 -e DATABASE_URL=sqlite:// recall-api:local
```

```bash
curl http://127.0.0.1:18080/health
```

```bash
docker stop recall-api-smoke
```

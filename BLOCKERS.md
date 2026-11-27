# Blockers

Things that could not be finished or need a human. Newest last.

## B1 Vercel will not auto-deploy the teammate's commits (22 Nov 2026)

**Status:** fixed on 23 Nov 2026.

Vercel's Hobby plan refused deployments of private-repository commits whose author isn't the account
owner ([Vercel docs](https://vercel.com/docs/deployments/troubleshoot-project-collaboration)), so every
frontend commit by Aleena showed a blocked deployment.

Fix: GitHub Actions now deploys (`.github/workflows/vercel.yml`). A push to `main` deploys to production;
a pull request from a branch of this repository gets a preview and a comment with its URL. The workflow
uploads a `git archive` with the owner's token, so the commit author no longer matters. Vercel's own Git
connection is disconnected, because setting `gitProviderOptions.createDeployments` to `disabled` did not
stop git deployments. Checked on a throwaway pull request (closed without merging): frontend build,
backend tests and preview all passed, and the second push made no git deployment. See
[DEPLOYMENT.md](DEPLOYMENT.md).

## B2 The Gemini free quota is smaller than the evaluation (22 Nov 2026)

**Status:** closed on 27 November 2026: the evaluation finished on the free tier (the last runs on main, `e1888ab`). Kept below for the record.

The free tier allows 500 requests a day for each model, reset at midnight Pacific time (13:00 in Pakistan;
12:00 while the US is on daylight time). The deployed app and the evaluation now use different keys
(D74), so evaluating never starves the demo, and neither key falls back to the other.

What was done (D76, D77):

- every prediction is stored in `eval/predictions/` apart from its score, so nothing is paid for twice
  and fixing labels costs no requests (`python eval/scripts/rescore.py`);
- each run counts its own requests per model and stops cleanly at 450;
- `eval/scripts/resume_daily.ps1` resumes in a fixed order and rebuilds results.md and the slides.

To finish, once a day after the reset, until results.md says neither INCOMPLETE nor interim:

```powershell
powershell -ExecutionPolicy Bypass -File eval/scripts/resume_daily.ps1
```

Then commit `eval/predictions/` and `eval/results/`. STATUS.md says how many days are left.

## B3 Three final checks were not run (23 Nov 2026)

**Status:** fixed on 23 Nov 2026.

1. Slide 7 no longer overclaims: extraction reads "small gain, mostly status updates" and screenshots
   "vision slightly ahead, OCR a close fallback".
2. `eval_results.pptx` passes the OOXML validator (schemas, relationships, content types, charts, slides).
   The first attempt failed only because the validator's own schema files sat past Windows' 260-character
   path limit; a blank control deck failed the same way, and both pass from a short path.
3. Both Mermaid diagrams in `docs/UNDERSTAND.md` render without errors (mermaid-cli with the installed
   Chrome) and match the text. The PNGs are in `docs/diagrams/`. Cosmetic only: in the architecture
   diagram two group titles have a connecting line through them.
4. The Docker image was not built locally. Render builds it from a git clone of `backend/`, so the image
   holds tracked files only: all 100 tracked files of `backend/` (`app/` 67, `tests/` 14, `scripts/` 10,
   `migrations/` 3, and `Dockerfile`, `.dockerignore`, `alembic.ini`, `pytest.ini`, both requirements
   files), plus the pip packages of `requirements.txt`. None has a secret-like name, and `git log` shows no
   `.env`, key or service-account file was ever committed (only `.env.example`). `.dockerignore` excludes
   `.env*`, `*.json`, `secrets/` and `uploads/` in case of a local build. Secrets reach the container only
   as Render environment variables and the Secret File mounted at `/etc/secrets/` at run time. Tests and
   scripts in the image are harmless but unnecessary; leaving them out would be a small `.dockerignore`
   change.

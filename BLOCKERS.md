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

**Status:** open, finishes by rerunning on later days. Nothing in the app is blocked.

The free tier allows 500 `generateContent` requests a day for each model (429
`GenerateRequestsPerDayPerProjectPerModel-FreeTier`, reset at midnight Pacific, 13:00 in Pakistan). A
full evaluation needs about 1,400 on `gemini-3.5-flash-lite`, so about three days.

What was done:

- the app falls back to `gemini-3.1-flash-lite` (its own quota) when the daily quota is gone (D68);
- the evaluation saves incomplete results and resumes from its cache (D69);
- numbers measured on the fallback model are labelled interim and kept apart.

To finish, after each reset until no section of `eval/results/results.md` says INCOMPLETE or interim:

```bash
python eval/scripts/run_eval.py all
```

```bash
python eval/slides/make_slides.py
```

Running it uses up the shipped model's quota for that day, so don't do it just before a demo. A paid key
removes the limit: the whole evaluation costs roughly one or two US dollars at list price.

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

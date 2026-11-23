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

**Status:** item 1 done; items 2 and 3 open, the owner decides.

Claude Code's permission classifier denied one combined command ("Undermining Oversight") without saying
which part it objected to, so none of it was retried another way. It would have:

1. changed one phrase on slide 7 that claimed more than the data shows. **Done on 23 November** at the
   owner's request: extraction now reads "small gain, mostly status updates" and screenshots "vision
   slightly ahead, OCR a close fallback";
2. run a schema validator on `eval_results.pptx`. The deck does open and export in PowerPoint;
3. render the two Mermaid diagrams in `docs/UNDERSTAND.md` offline with a copy of Mermaid from npm.
   Open the file on GitHub to check that they render.

Earlier, a combined Docker command was also denied. The build, run and health check were then run alone,
so the image's contents were never inspected for secret files (`.dockerignore` excludes them, and Render
builds from git, which has none).

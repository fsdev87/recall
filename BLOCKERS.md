# Blockers

Things that could not be finished or need a human. Newest last.

## B1 Vercel will not auto-deploy the teammate's commits (22 Nov 2026)

**Status:** open, needs a decision by the team. Does not block the backend.

Vercel's Hobby plan does not support collaboration on private repositories: the commit author must be
the owner of the Vercel account that holds the project
([Vercel docs](https://vercel.com/docs/deployments/troubleshoot-project-collaboration)). Frontend
commits pushed by anyone else will show a blocked deployment.

Options, all for the account owner:

1. Run `python scripts/deploy_vercel.py deploy` from `backend/` after the teammate pushes. Free.
2. Move the Vercel project to the account of whoever writes the frontend.
3. Upgrade to Vercel Pro and add the teammate. Paid.
4. Make the repository public. This was not done, because visibility is the owners' decision.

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

**Status:** open, the owner decides.

Claude Code's permission classifier denied one combined command ("Undermining Oversight") without saying
which part it objected to, so none of it was retried another way. It would have:

1. changed one phrase on slide 7 from "examples fix format and edge cases" to "small gain, mostly status
   updates". **The current phrase claims more than the data shows** (0.993 vs 0.981 F1). To change it, edit
   that string in `eval/slides/make_slides.py` and run `python eval/slides/make_slides.py`;
   since the 23 November run, slide 7 also says "layout helps the model pick fields" for screenshots, where
   the vision model leads OCR by only 92% to 90%. That overclaims too and waits for the same decision;
2. run a schema validator on `eval_results.pptx`. The deck does open and export in PowerPoint;
3. render the two Mermaid diagrams in `docs/UNDERSTAND.md` offline with a copy of Mermaid from npm.
   Open the file on GitHub to check that they render.

Earlier, a combined Docker command was also denied. The build, run and health check were then run alone,
so the image's contents were never inspected for secret files (`.dockerignore` excludes them, and Render
builds from git, which has none).

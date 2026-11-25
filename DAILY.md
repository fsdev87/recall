# The daily run

Once a day, **after 13:00 in Pakistan** (when the Gemini free quota resets), open PowerShell in the repo
root and run:

```powershell
powershell -ExecutionPolicy Bypass -File eval/scripts/resume_daily.ps1
```

That is all. It takes 1 to 2 hours, so leave the laptop on and awake (plugged in, sleep off).

## What it does

1. **Applies label fixes.** Only if a verification sheet in `eval/datasets/verify/` holds fixes; none do now
   (the labels were checked by an AI annotator instead, `eval/datasets/VERIFICATION_LOG.md`). No API calls.
2. **Evaluates** with the evaluation's own key (`GEMINI_EVAL_API_KEY`), never the app's. It stops at 450
   requests per model. Order:
   1. Q&A on the agent;
   2. the SQL-only and RAG-only baselines;
   3. corrections;
   4. anything else unfinished;
   5. latency re-timing.
3. **Regrades everything from the stored answers** and writes `eval/results/results.md`. No API calls.
4. **Updates the documents:** rebuilds the slides, copies the numbers into `docs/UNDERSTAND.md` and the
   proposal, and rebuilds `proposal.docx` and `proposal.pdf`.
5. **Commits and pushes** those files. It pulls with rebase first and never force-pushes. Add `-NoPush` to
   only commit.

The log is in `eval/.cache/daily_<date>.log` (the scheduled runs write to `eval/results/logs/`). Its last lines ("left to do") say what the next run covers.

## Rules

- **Not on demo day before the demo.** It doesn't touch the app's key, but it pushes commits. Keep the day
  quiet.
- If it says the quota is used up straight away, someone already spent today's quota. Try tomorrow.
- It is safe to run twice in a day: the second run spends only what is left and applies nothing twice.

## Other commands, when you need them

| when | command |
|---|---|
| to fetch the public transcription clips again | `python eval/scripts/fetch_fleurs.py` |
| to check the labels again with the AI annotator (cached, free on rerun) | `python eval/scripts/ai_verify.py all` |
| to regrade now, without waiting for the daily run (no API calls) | `python eval/scripts/rescore.py` |
| to refresh the numbers in the guide and proposal | `python eval/scripts/sync_numbers.py` |

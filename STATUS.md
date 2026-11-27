# Status (26 November 2026, 21:45)

**All remaining work is done by Claude (Claude Code), and disclosed as such in
[docs/submission/ai_tool_declaration.md](docs/submission/ai_tool_declaration.md).** No person labelled data, recorded
audio or wrote the evaluation. Two scheduled runs (Thursday and Friday, 13:20 PKT) finish the evaluation, rebuild
every document and tag the submission. What people still do is at the end of this file.

## URLs

| | URL | state |
|---|---|---|
| App | https://recall-six-pearl.vercel.app | all ten screens of SPEC section 8 |
| API | https://recall-api-ojmv.onrender.com ([docs](https://recall-api-ojmv.onrender.com/docs)) | live, serving the presentation user (D81) |
| Database | Supabase Postgres, Singapore | revision `0001_v2`, row-level security on every table |

**The API has no login. Anyone with the URL can read and change the demo data. Use synthetic data only.**

## Done on 25 and 26 November (by Claude Code)

| | result |
|---|---|
| Label verification | an independent AI annotator (`openai/gpt-oss-120b` on Groq, a different family from Claude and Gemini) reviewed every gold item; Claude adjudicated all 84 disagreements and 8 audit flags; the first pass changed none, and a strict re-examination on 27 November **changed 3 event types and marked 8 labels ambiguous** (either reading accepted, strict scores reported too); every decision logged in [eval/datasets/VERIFICATION_LOG.md](eval/datasets/VERIFICATION_LOG.md). Groq serves no Llama chat model any more, hence gpt-oss (D83) |
| Label agreement | the same annotator labels the 20% overlap blind; Cohen's kappa between the two AI annotators goes to `eval/results/label_agreement.json` |
| Transcription | 50 public Google FLEURS test clips (25 English, 25 Urdu, CC BY 4.0), streamed, 31 MB (D84). No own recordings, no synthetic audio. Code-mixed speech is not evaluated in A3 (planned for A4). The recording tools are archived in `eval/archive/` |
| Q&A | agent 100 of 100 and SQL-only 100 of 100 answered; RAG-only 56 of 100 (44 left for Friday). Thursday's 13:20 run was stopped by a shutdown and rerun by hand at 20:09; it used the full 450 and pushed |
| Transcription | measured on FLEURS: WER English 5.2% (large-v3) vs 5.7% (turbo), Urdu 66.1% vs 56.9%. Urdu is about 19% when Whisper writes Urdu script; on 8 to 10 of 25 Urdu clips it wrote Hindi script because the app sends no language hint (fix for A4: `language=ur`). Diacritics no longer split words in scoring (D86) |
| Latency | re-timed on a fixed, clearly labelled 30-question sample on Friday (D85) |
| Demo | automated rehearsal of DEMO.md on production with Playwright: **14 of 14 steps passed**; backup video and screenshots in `docs/submission/demo_backup/`; demo data reset afterwards, **12 of 12 checks** |
| Submission package | [docs/submission/SUBMISSION.md](docs/submission/SUBMISSION.md), `links.txt`, placeholders for the two approval PDFs |
| Disclosure | the AI tool declaration, proposal (Data and Evaluation), slides, UNDERSTAND.md and VIVA_SPLIT.md say plainly that labels are AI-made and AI-checked |

## The two scheduled runs

Windows Task Scheduler, current user, one time each:

| task | when | what |
|---|---|---|
| Recall eval - Thursday 26 Nov | Thu 26 Nov 13:20 PKT | `resume_daily.ps1 -LogDir eval\results\logs`: corrections, the rest of the baselines, FLEURS transcription, judge grades left over, latency with what is left; regrade, documents, commit, push |
| Recall eval - Friday 27 Nov (final) | Fri 27 Nov 13:20 PKT | `... -LatencySample 30 -Final`: the 44 RAG-only questions (about 140 requests), corrections (about 90), latency on the 30-question sample, a full regrade, results.md, slides, UNDERSTAND.md, proposal docx/pdf, push, then waits for CI and runs `scripts/tag_submission.ps1` (tag `a3-submission`). Expected to finish well before 18:00 |

Logs: `eval/results/logs/daily_<date>.log` (not committed). A run waits for any earlier evaluation still running.

**What must stay on, both days from 13:20 until about 18:00 PKT:**

- the laptop switched on and **plugged in** (the tasks run on battery too, but a flat battery stops them);
- **not shut down or hibernated**. Sleep is allowed: the tasks wake the laptop. But it must stay awake once the run
  starts, so set "Sleep: never" while plugged in for these two afternoons. Last night's run lost its connection
  at 23:16, most likely because the laptop slept;
- **logged in to Windows** as the same user (the tasks run only when that user is logged on);
- **internet on** (Gemini, Groq, Supabase and GitHub). If the connection drops, nothing is lost: the next run
  redoes what failed.

If Friday's log does not end with "Tagged ... as a3-submission", run
`powershell -ExecutionPolicy Bypass -File scripts/tag_submission.ps1` by hand.

## What people must do (humans only)

| order | who | task | time |
|---|---|---|---|
| 1 | Mustafa | keep the laptop on, plugged in, logged in and online on Thu and Fri afternoons (above) | none |
| 2 | both | print the TA's approval email and the instructor's feedback email to PDF: `docs/submission/approval_ta.pdf` and `approval_instructor.pdf` (replace the placeholders) | 10 min |
| 3 | Mustafa | after Friday's run: open `eval/slides/eval_results.pptx`, File, Export, PDF, save as `docs/submission/eval_results.pdf` | 5 min |
| 4 | both | read and sign `docs/submission/ai_tool_declaration.md` | 10 min |
| 5 | both | study [docs/VIVA_SPLIT.md](docs/VIVA_SPLIT.md): Aleena the backend crash course (2 h), Mustafa the frontend and business one (1.5 h); rehearse DEMO.md out loud once, then `cd backend; python scripts/demo_reset.py` | 4 h |
| 6 | Mustafa | upload on Google Classroom (SUBMISSION.md, "What we do on submission day") | 15 min |
| 7 | both | present the demo and the viva on Saturday | |

## Blockers

Details are in [BLOCKERS.md](BLOCKERS.md). B2 (free quota smaller than the evaluation) closes with Friday's run.

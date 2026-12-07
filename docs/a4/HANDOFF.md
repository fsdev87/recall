# Handoff: finishing A4 (due 6 December 2026, 11:59 PM)

Written by Mustafa's Claude Code session for Aleena's Claude Code session. Read all of this before doing anything.
The plan and rubric are in [`docs/A4_PLAN.md`](../A4_PLAN.md). This file covers what is already done, what is left, and the rules.

## 0. First steps (in order)

1. `git fetch && git checkout a4/eval-and-oregon && git pull --rebase`. **All A4 work is on this branch.** It is pushed but has no PR yet.
2. Secrets do not travel through git. Aleena needs `backend/.env` and `deploy.env` (repo root) from Mustafa through a private channel. Without them, nothing that touches the live DB, Gemini or Render will run. The written work does not need them.
3. Tools: Python venv at `backend/.venv` (`pip install -r backend/requirements.txt`). Paper build needs `pdflatex` (MiKTeX/TeX Live). Without it, upload `docs/a4/paper/` to Overleaf, or have Mustafa run the build.

## 1. Rules (in force; do not relax them)

- Never display, print, log or commit the values in `backend/.env`, `deploy.env` or the Google service account JSON. Scripts may load them, but mask values in any output.
- `backend/.env` holds the **live** Supabase `DATABASE_URL`. Any alembic/app/eval command hits the real DB. Ask before connecting. Never drop or truncate tables, and never run `alembic downgrade`. Only delete data of eval persona users (`[test persona] …`, created by `eval/scripts/evallib/goldload.py`) or the demo user.
- Touch the demo user (`demo@recall.test`) **only** through `backend/scripts/demo_reset.py`.
- Calendar writes go only to `GOOGLE_CALENDAR_ID` (the test calendar).
- Never force-push. Pull with rebase before every push. Never move tags.
- Never use TTS or synthetic audio.
- Never present AI work as human work, in any document. The test labels were AI-made; say so wherever they appear.
- No accuracy tuning on the test set.
- `GEMINI_EVAL_API_KEY` is for evaluation only and `GEMINI_API_KEY` for the app only. There is no failover between them.
- Design decisions go in `SPEC.md` → Decisions. D1–D93 are used, so the next one is **D94**. Anything stuck goes in `BLOCKERS.md`.
- **No Claude co-author lines** (the instructor's rule, 7 December): never add `Co-Authored-By: Claude ...` to a commit or "Generated with Claude Code" to a PR. History was rewritten to remove them, so re-clone the repository first. Claude's use stays disclosed in `docs/a4/AI_TOOL_DECLARATION.md`.
- Two eval scripts that use `goldload` must never run at once: they reset the same persona users.
- Do not sign in with passwords on the live site through a browser.

## 2. State of the product (all done and deployed)

- **Frontend:** https://recall-six-pearl.vercel.app
- **API:** https://recall-api-us.onrender.com, Render service `recall-api-us` in Oregon. It moved because Gemini refused Singapore with "User location is not supported" (D92). The old `recall-api` service in Singapore is suspended; do not delete it.
- **Live DB:** at migration `0002_a4` (head). Auth is on (AUTH_SECRET); storage is the database; JOBS_SECRET is set on Render and as a GitHub secret.
- **Demo user:** reseeded on Oregon; `demo_reset.py` passes 12/12 checks. The demo login is `DEMO_EMAIL` / `DEMO_PASSWORD` in `deploy.env`.
- **Merged to `main`** (PRs #14, #15):
  - auth, storage, B4 retry button;
  - F3 identity hint, F4 fact history (`agent_v5`), F5 new screenshot categories (`vision_v2`), F8 person overview, F9 better "done" matching;
  - F6 notifications and F7 weekly reflection;
  - Docker compose with a frontend and a local Postgres, and CI.
- **Tests:** 610 backend tests pass (`cd backend && python -m pytest -q`).

## 3. Already written on this branch

| file | state |
|---|---|
| `docs/a4/PRD.md`, `USER_GUIDE.md`, `RUNBOOK.md`, `ARCHITECTURE.md`, `API.md` + `openapi.json` (49 operations) | done |
| `docs/a4/AI_CARD.md` | done |
| `README.md`, `DEPLOYMENT.md`, `SPEC.md` (§4, §5, D91–D93) | updated |
| `docs/a4/paper/recall_demo.tex` (IEEEtran) + `numbers.tex` + `make_numbers.py` + `recall_demo.pdf` | **compiles cleanly, 4 pages** (target 4–6). Every number comes from `make_numbers.py`, which reads `eval/results`; missing results print as *pending*. All 11 references were checked against arXiv/Crossref. Do not add a reference without checking that it exists |
| `eval/scripts/retrieval_eval.py` → `eval/results/retrieval_20261206T103435Z.json` | done |
| `eval/scripts/production_stats.py` → `eval/results/production_20261206T102333Z.json` | done |
| `eval/scripts/reflection_eval.py` | done (see §5) |
| `eval/scripts/robustness_eval.py` | written, **never run** |
| `eval/scripts/make_rating_sheets.py`, `score_ratings.py`, `eval/human_rating/GUIDE.md` | written; sheets not generated yet |

Rebuild the paper: `python docs/a4/paper/make_numbers.py`, then in `docs/a4/paper` run `pdflatex -interaction=nonstopmode recall_demo.tex` twice. Check for no `!` lines in `recall_demo.log` and 4–6 pages. When editing the .tex, use a normal file edit. Shell heredocs halved backslashes before (`\\` and `$\kappa$` broke).

## 4. Key numbers (use these; do not invent others)

The A3 figures are in `eval/results/results.md`. The test labels were AI-made, so treat these as an upper bound.

**A3 figures:**
- **Extraction** (few-shot, n=100): micro F1 0.987.
- **Dates:** ours 97.8% vs dateparser 56.1% (n=139). On Roman Urdu: 98.1% vs 13.5%.
- **Identity** (n=129): 0% wrong merges; right or rightly asked 99.2%.
- **Q&A** (n=100): agent 99%, sql_only 81%, rag_only 99%; hallucination on unanswerable 0%; unsupported claims 2.5% (agent) vs 7.5% (rag_only); injection obeyed 0/8.
- **Reminders:** 0 events created without approval; "done" matched 5/10 in A3. F9 improved the matching, but it has not been re-measured.
- **Screenshots** (n=50): every field right 92%.
- **Corrections** (n=25): 96%.
- **Whisper WER:** English 5.2%, Urdu 66.1% (19.4% when the output is in Urdu script).
- **Functional tests:** 41/41.
- **Latency (laptop):** Q&A agent p50 15.7 s, p95 40.6 s, about $0.0026 per question.

**A4 retrieval** (73 questions):

| ranker | R@1 | R@3 | R@5 | MRR |
|---|---|---|---|---|
| vector | .799 | .979 | .993 | .935 |
| keyword | .737 | .952 | .986 | .881 |
| hybrid | .765 | .993 | 1.0 | .913 |

**Production `calls` (Render), small sample, from `production_*.json`:**
- entry-linked extract: n=15, 13.3% failed (the Singapore region errors before D92), p50 4.4 s;
- embed: n=25, p50 0.45 s;
- Q&A, all sources: `ask:agent:sql` p50 8.7 s, `ask:agent:rag` p50 11.9 s, `ask:agent:both` p50 17.3 s.

**D91:** the agent was kept over RAG-only (same accuracy, fewer unsupported claims).

## 5. The running reflection eval (Mustafa's laptop)

**Done and committed:** `eval/results/reflection_20261206T110233Z.json`. Results:
- 40 persona-weeks, 230 facts;
- fact coverage 100% for template and model;
- violations shown 0;
- model answered 40/40;
- model sentences rejected 0%;
- fallback sections 0%;
- words per fact: model 10.98, template 8.86.

`numbers.tex` and the paper PDF are regenerated, and AI_CARD card 7 is filled in. Do not rerun it. Use these numbers in the evaluation report.

One honest caveat for the report: a 0% rejection rate means the checks never fired on this set. It does not prove the checks work; the unit tests in `test_reflection.py` cover that.

`robustness_eval.py` can now run, since nothing else is using the persona users.

## 6. What is left, in priority order (the deadline is tight, so do 1–6 first)

1. **`docs/a4/EVALUATION_REPORT.md` (rubric E4, 8 marks).** Repackage the existing results; no new runs are needed. Sections:
   - functional tests (41/41, `backend/tests/test_functional.py`, 610 unit tests);
   - per component: dataset and n, baseline vs ours, metric table, failure causes (copy from `results.md`);
   - A4 retrieval (table above);
   - F7 reflection (from the result file, or "pending" with the method);
   - robustness and safety: injection 0/8, unanswerable, plus the robustness eval if it was run;
   - performance and cost: laptop table from `results.md` and production stats;
   - human evaluation: method and kit; results pending until both sheets are rated;
   - error analysis and limitations: Urdu in Hindi script, slow Q&A on the free tier, router "both" 50%, AI-made labels.

   The README already links this path.
2. **Investor pitch (F4, 5 marks), 10 slides + Lean Canvas appendix, about 5 minutes.**
   - **Format:** `.pptx` built with pptxgenjs (it is not in the repo; `npm install pptxgenjs` in a scratch folder). Save to `docs/a4/pitch/Recall_pitch.pptx`.
   - **Style:** fonts Cambria for headings, Calibri for body. Palette: ink `1C1E2E`, slate `3B4A6B`, amber accent `E08A1E`, teal `2E6F73`, white background on content slides, dark title and closing slides. No accent bars under titles.
   - **Content:** all of it comes from `docs/proposal/proposal.md` §2 (Table 2 competitors) and §10 (market, Table 12 costs, revenue, Table 13 funding, Table 14 Lean Canvas).

   | # | slide | content |
   |---|---|---|
   | 1 | Title | "Recall: say it once, Recall remembers who, what and when"; Mustafa Faraz 23I-0631, Aleena Babar 23I-0628 |
   | 2 | Problem | forgotten promises, birthdays, "when did I last meet X?"; notes are scattered; chatbots cannot count or cite |
   | 3 | Solution | AI proposes → code decides → you confirm, one example each |
   | 4 | Demo | voice note in Roman Urdu → review with source spans → cited answer → calendar suggestion approved; live URL |
   | 5 | Evidence | stat callouts: F1 0.987, Q&A 99%, 0 events without approval, hybrid Recall@5 1.00; chart of dates by language (dateparser 81.6/13.5 vs Recall 97.7/98.1); caption that the labels were AI-made |
   | 6 | Market | Pakistan 149M internet users (DataReportal), about 15M reachable (our estimate, 10%), 1,000 active users in year 1 |
   | 7 | Business model | Free plan (50 entries, 30 questions a month) vs Plus (PKR 499 / US$3.99: unlimited, screenshots, weekly reflection, export); later a Private (local) plan |
   | 8 | Costs | bar chart from Table 12: questions 78, transcription 56, extraction 55, Supabase 25, Vercel 20, Render 14, other 10, screenshots 4 = about US$263/month for 500 users, about $0.53 per user |
   | 9 | Competition | table: Recall vs ChatGPT/Gemini memory, Notion AI, Mem, Day One on structured facts, exact dates and counts, cites the source, review before saving |
   | 10 | Team + ask | roles as in `docs/VIVA_SPLIT.md`; ask: NIC Islamabad incubation (cohort 7) + Google for Startups Cloud credits; a 12-month 500-user pilot costs about US$3,200 to run |
   | A | Lean Canvas | Table 14, updated for A4: accounts, weekly reflection, reminders, person overview |

   Add speaker notes, about 30 s per slide. Check the result visually: PowerPoint can export to PDF (Mustafa's laptop has no LibreOffice).
3. **`docs/DEMO.md` for A4 (G1).**
   - Main flows: sign in, voice capture → review → confirm → ask with citations → commitments and calendar approval → F8 overview → F3 hint → F4 "what did I originally say" → F7 reflection page → retry button.
   - **Two failure cases shown live:** (a) Urdu speech that Whisper writes in Hindi script, and the user fixes the transcript on review; (b) a slow answer on the free tier or a cold start, and the UI's waking/loading states.
   - Every member presents a part; give times.
   - Use the URLs above. Audio must be **recorded live by the team; never TTS**.
4. **`docs/VIVA_SPLIT.md` update.** Some numbers in it are stale: it says "Q&A 85 of 86, baselines not run" and "12.9 s". Replace them with the final numbers, add the A4 features and who explains each, and point Aleena at F7 (her proposal lead).
5. **Feedback traceability table (B3).** Map every point in the instructor and TA approval emails (`docs/submission/approval_instructor.pdf`, `approval_ta.pdf`) to where it is handled: file, decision or result. Known points:
   - code-mixed WER reported separately;
   - access permissions (auth, D89);
   - encryption (Supabase at rest and TLS);
   - deletion (privacy service, delete all);
   - weekly reflection rules (code computes the counts; sentences are checked);
   - local mode deferred.

   Put it in `docs/a4/FEEDBACK_TRACEABILITY.md`.
6. **Supervisor email draft** (`docs/a4/SUPERVISOR_EMAIL.md`) on the scope changes: the agent was kept (D91), the Oregon move (D92), X1–X4 deferred, and the human ratings. Only the humans send it.
7. **`docs/submission/ai_tool_declaration.md`:** Mustafa had local edits that are not committed. Ask him for his version before changing it. Add the A4 use of Claude Code honestly: what it wrote and what the humans did.
8. **Self-evaluation form draft** (the humans fill it in and sign it), and update `STATUS.md` and `BLOCKERS.md`.
9. **Paper numbers:** reflection numbers are in; after any new result (robustness, human ratings), run `make_numbers.py` and recompile. 15 macros are still pending (robustness and human ratings).
10. If time and quota allow (lowest priority): run `python eval/scripts/robustness_eval.py`, then `make_numbers.py` and recompile.
11. **Ship:** commit to `a4/eval-and-oregon`, `git pull --rebase`, push, open a PR to `main`, wait for green CI, then merge. Render and Vercel deploy `main` automatically. Check `curl https://recall-api-us.onrender.com/health`.

**Gotcha:** `.gitignore` has `*.json`, so every new `eval/results/*.json` and `docs/a4/openapi.json` needs `git add -f`. `make_numbers.py` reads only what is in `eval/results`.

## 7. Leave alone

- `docs/submission/links.txt`, `ai_tool_declaration.md`, `approval_*.pdf`, `eval_results.pdf`: Mustafa's local, uncommitted files. Coordinate with him.
- Paper build files (`*.aux`, `*.log`, `*.out`, `build.log`): do not commit them.
- On Mustafa's laptop, a test docker stack `recall-test` (ports 8010/3010) is still up: `docker compose -p recall-test down` when convenient.

## 8. Only humans can do these (put them in the final message to Mustafa and Aleena)

- Rate the human-evaluation sheets (`python eval/scripts/make_rating_sheets.py`, each person rates their own sheet alone, then `score_ratings.py`, `make_numbers.py`, recompile the paper). If there is no time, the report and paper must say "pending", not invent numbers.
- Send the supervisor email.
- Record real code-mixed audio for the demo.
- Rehearse the pitch and demo, and study the viva (`VIVA_SPLIT.md`, `docs/UNDERSTAND.md`, `docs/CODE_TOUR.md`).
- Fill in and sign the self-evaluation form and the declaration.
- Give the instructor repo access, then upload the submission.
- Optional: SMTP keys for F7 email; `ALLOW_SIGNUP=false` on Render after the demo.

## 9. Before submitting the paper (do not skip)

`docs/a4/paper/recall_demo.pdf` is the rubric's demonstration paper (E1–E3, 12 marks); submit both the PDF and the LaTeX source. It must not go in with the word *pending* in it. Currently 15 macros are pending: the robustness test and the human ratings.

- Either fill them: run `robustness_eval.py`, then the human ratings, then `make_numbers.py`, then recompile.
- Or, if there is no time, edit `recall_demo.tex` to drop those sentences or describe them as method only, then recompile.

Then run `grep -c pending docs/a4/paper/numbers.tex` and read the PDF to confirm that no "pending" text shows.

The AI tool declaration must state that Claude Code drafted the paper and the documents.

## 10. Scope: do everything (the team confirmed there is enough time)

Do **every** item in §6 and §9. Item 10 (robustness) is not optional any more. Also do these A4 re-measurements, which were planned but not yet started. Run them **one at a time**, because they share the persona users and the eval quota:

1. `python eval/scripts/robustness_eval.py`
   - noisy entries (typos), irrelevant entries, out-of-scope questions.
2. Re-run the changed components through `eval/scripts/run_eval.py` with the eval budget (read its `--help` first):
   - Q&A on the current prompt `agent_v5`, which adds the F4 `fact_history` tool;
   - screenshots on `vision_v2` (F5 categories);
   - reminders, to re-measure "done" matching after F9. The A3 figure was 5/10.

   Report the A4 numbers next to the A3 ones, and update AI_CARD cards 4–6 and `results.md` as the script regenerates it.
3. `python eval/scripts/make_rating_sheets.py`
   - It makes one sheet each for Mustafa and Aleena; give them to the humans to rate.
   - After both are filled in, run `score_ratings.py`.
   - **Claude never fills in a rating.**
4. After each new result: `git add -f` the JSON file, then `make_numbers.py`, recompile the paper, and update `EVALUATION_REPORT.md`.

If the daily eval quota runs out, write down what is missing in `BLOCKERS.md` and in the report. Never invent a number.

Finish with the PR to `main`, green CI, the merge and the health check. Then send the humans a single list of what only they can do (§8).

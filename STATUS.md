# Status (24 November 2026, early morning)

**All ten screens are merged and live against the deployed API, which now serves a clean presentation
user built for the demo. The evaluation is not finished (about two more daily runs) and its labels are not
yet human-verified.**

## URLs

| | URL | state |
|---|---|---|
| App | https://recall-six-pearl.vercel.app | all ten screens of SPEC section 8, deployed by GitHub Actions on every merge |
| API | https://recall-api-ojmv.onrender.com ([docs](https://recall-api-ojmv.onrender.com/docs)) | live, serving the presentation user (D81); kept awake 08:00 to 23:00 this week |
| Database | Supabase Postgres, Singapore | revision `0001_v2`, row-level security on every table |

**The API has no login. Anyone with the URL can read and change the demo data. Use synthetic data only.**

## What happened in this round

| | result |
|---|---|
| Pull requests #8, #9, #10, #12 (frontend) and #13 (proposal) | all reviewed and merged with merge commits; no must-fix items. See [PR_REVIEW.md](PR_REVIEW.md) |
| Production after each merge | checked on the live app; nothing broke, nothing reverted |
| Preview links | the API now accepts this project's Vercel previews (D80); previews still need a Vercel login |
| Demo kit | `backend/scripts/demo_seed.py` and `demo_reset.py`, [docs/DEMO.md](docs/DEMO.md), and a product and architecture slide at the start of the deck |
| Viva | [docs/VIVA_SPLIT.md](docs/VIVA_SPLIT.md): who presents what, two crash courses, 40 cross-questions |
| App-key requests used this round | about 25 of the 40 allowed (one test entry, one question with provider retries, demo embeddings, one poster) |
| Eval-key requests | none, as asked: today's daily evaluation run was skipped |

## What works end to end, against SPEC section 3

| id | feature | backend | screens | checked live |
|---|---|---|---|---|
| F1 | Capture: voice, text, edit with diff | done | done | text capture through the app; voice only by script |
| F2 | Extraction, review, commit | done | done | yes |
| F3 | Identity, merge, split | done | done | candidate cards for two Hamzas; merge and split not clicked live |
| F4 | Source-grounded Q&A | done | done | yes, with citations |
| F5 | Screenshots | done | done | the demo poster, through the API |
| F6 | Commitments, reminders, approvals | done | done | approve wrote one test event |
| F7 | Weekly reflection email | A4, not started | | |
| F8 | Profiles and timeline | basic, done | done | yes |
| F9 | Corrections and conflicts | done; matching "I sent it" inside an entry is weak | done | the conflict buttons not yet clicked live |

Never tried through the app: a real voice recording, merge and split, and resolving a conflict. Do them
once while rehearsing (DEMO.md).

## Estimated completion (a judgement)

| part of A3 | weight | done | contributes |
|---|---|---|---|
| Backend and AI pipelines | 55% | about 97% | 53 |
| Frontend screens (SPEC section 8) | 30% | about 90% (all screens merged; small fixes in PR_REVIEW.md) | 27 |
| Evaluation and verified data | 15% | about 70% (harness and stored predictions done; 2 runs and the label checks left) | 10.5 |
| **A3 overall** | | | **about 90%** |

A3 is 65 to 70 percent of the whole product, so the whole product is at **about 60 percent**.

## Evaluation

The numbers are unchanged since 23 November. Full tables are in
[eval/results/results.md](eval/results/results.md). **All labels are AI-drafted and unverified, so treat
every number as an upper bound.**

| component | baseline | ours | n | run |
|---|---|---|---|---|
| Dates, accuracy | 54.7% dateparser | **96.4%** | 139 | complete |
| Identity, wrong merges | 2.3% | **0%** (F1 0.865 vs 0.969: ours asks instead of guessing) | 129 | complete |
| Extraction, F1 | 0.975 zero-shot | **0.987** | 100 | complete |
| Commitments missed / events without approval | | **1 of 47 / 0** | 100 | complete |
| Screenshots, every field right | 90% OCR + LLM | **92%** | 50 | complete |
| Q&A agent, all types | not run yet | **98.8%** (85/86) | 86 of 100 | incomplete |

Q&A latency was 12.9 s at p50 and 34.9 s at p95 on the old code. The 24 November changes (D78) are
projected to bring it to about 10 s and 28 s; the next daily runs measure it.

### Daily runs left

Each run spends at most 450 requests per model on the eval key. Estimated from the requests the stored
answers took:

| run | covers | requests on `gemini-3.5-flash-lite` |
|---|---|---|
| 1 | Q&A questions 87 to 100 on the agent (about 55), then the SQL-only and RAG-only baselines as far as the budget goes (about 390, so roughly 110 of their 200 questions) | 450 |
| 2 | the rest of the baselines (about 300), then corrections on the shipped model (about 90), then latency re-timing with what is left (about 60, so 15 questions) | 450 |
| 3 (latency only) | re-time the remaining agent questions on the new code (about 280) | about 280 |

**Two runs complete every accuracy number; the third only finishes the latency measurement.**
Transcription needs the 60 recordings first. Rescoring after label fixes costs no requests
(`rescore.py`). A judged question whose gold answer changed needs one judge request, made by the next
daily run.

## Blockers

Details are in [BLOCKERS.md](BLOCKERS.md).

- **B1** (Vercel blocking the teammate's commits): fixed, deploys go through GitHub Actions.
- **B2** (free quota smaller than the evaluation): open by design; finishes with the daily runs above.
- **B3** (skipped checks): fixed.

## Decisions the team should look at

- **D38:** "my cousin Hamza" asks instead of auto-linking.
- **D68:** the app falls back to `gemini-3.1-flash-lite` when the daily quota is gone.
- **D74:** two Gemini keys, one per job, with no failover between them.
- **D78:** `/ask` overlaps the intent check with the agent; a correction costs one unused model call.
- **D81:** the deployed API serves the presentation user. To switch back:
  `python scripts/deploy_render.py deploy --demo-user-id <the id in backend/.env>`.

## What people must do now

Run commands from the repo root with the backend virtual environment active, except where it says `cd backend`.

**Aleena**

1. Fix the small items in [PR_REVIEW.md](PR_REVIEW.md) on a new branch and open a pull request. The first
   two matter for the demo: the slow-answer message on Ask, and checking the inbox after a network error on
   Capture.
2. Apply the four proposal updates in PR_REVIEW.md and rebuild the docx and pdf.
3. Follow your crash course in [docs/VIVA_SPLIT.md](docs/VIVA_SPLIT.md) (about 2 hours).

**Mustafa**

1. **Every day after 13:00 (Pakistan):** run the evaluation, then commit `eval/predictions` and
   `eval/results`:
   ```powershell
   powershell -ExecutionPolicy Bypass -File eval/scripts/resume_daily.ps1
   ```
2. Follow your crash course in docs/VIVA_SPLIT.md (about 1.5 hours).

**Both**

1. **Label the overlap blind first** (`eval/datasets/verify/overlap_items.md`), then compute kappa:
   ```powershell
   python eval/scripts/kappa.py
   ```
2. **Hand-verify labels** with `eval/datasets/VERIFY.md`: Mustafa personas 1 to 4, Aleena 5 to 8. Fix the
   sources in `eval/generate/`, then rebuild and regrade. Rescoring costs no API requests:
   ```powershell
   python eval/generate/build.py
   ```
   ```powershell
   python eval/scripts/rescore.py
   ```
3. **Record the audio** (30 notes each, `eval/datasets/transcription/scripts_*.md`), then:
   ```powershell
   powershell -File eval/scripts/run_after_recordings.ps1
   ```
4. **Rehearse the demo** with [docs/DEMO.md](docs/DEMO.md), record the backup video, then reset the demo data:
   ```powershell
   cd backend; python scripts/demo_reset.py
   ```
5. Before the viva: update section 6 of docs/UNDERSTAND.md and Table 10 of the proposal from the new
   `results.md`.

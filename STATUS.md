# Status (24 November 2026, 10:00)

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

## What ## Done on 24 November (morning)

- All 9 frontend review fixes, checked on production.
- Live QA on a throwaway user, 28 of 28 checks: merge and split, all four conflict resolutions, the
  Wednesday-not-Tuesday correction, "I already sent", a TTS voice note, and the same flows in the UI.
  One bug found and fixed: split kept a relation that came only with a merge (two tests added). Demo data
  reset afterwards (12 of 12 checks).
- Proposal: TA approval (Sohaib Sulman) with the instructor's feedback, the 60 to 75% target, and the
  review updates. Docx and pdf rebuilt.
- Tools: record_clips.py, audit_labels.py (8 flags), verification spreadsheets, apply_verification.py,
  kappa from the sheets, sync_numbers.py, the submission package, tag_submission.ps1 (not run), and a
  one-command daily run (DAILY.md).
- About 32 app-key requests used this round; none on the eval key. The daily run did **not** run: it was
  before 13:00 PKT.

## What people must do now (humans only)

| order | who | task | time |
|---|---|---|---|
| 1 | Mustafa | today after 13:00: `powershell -ExecutionPolicy Bypass -File eval/scripts/resume_daily.ps1` (DAILY.md), and again on 25 and 26 Nov | 2 min to start, 1 to 2 h unattended |
| 2 | both | blind overlap sheet (`eval/datasets/verify/overlap_<name>.xlsx`), then `python eval/scripts/kappa.py` together | 45 min each + 20 min together |
| 3 | both | main verification sheet (`verify/<name>.xlsx`, VERIFY_HOWTO.md); the daily run applies the fixes | 1.5 to 2 h each |
| 4 | both | record 30 voice notes each: `python eval/scripts/record_clips.py --speaker <name>` (HOW_TO_RECORD.md), then `run_after_recordings.ps1` | 40 min each |
| 5 | both | save the approval emails as PDFs in `docs/submission/`, fill the kappa line and sign `ai_tool_declaration.md` | 15 min |
| 6 | Aleena | backend crash course (docs/VIVA_SPLIT.md) | 2 h |
| 7 | Mustafa | frontend and business crash course (docs/VIVA_SPLIT.md) | 1.5 h |
| 8 | both | rehearse docs/DEMO.md twice, record the backup video, then `cd backend; python scripts/demo_reset.py` | 1.5 h |
| 9 | Mustafa | export the slides to PDF from PowerPoint; run `scripts/tag_submission.ps1`; submit (docs/submission/SUBMISSION.md) | 30 min |

## Day-by-day plan to Saturday

| day | what |
|---|---|
| Tue 24 | after 13:00: daily run 1 (Q&A 87 to 100, then baselines). Both: blind overlap sheets. |
| Wed 25 | daily run 2 (rest of the baselines, corrections, some re-timing). kappa; main sheets; record voice notes. |
| Thu 26 | daily run 3 (latency, applies label fixes and regrades everything); transcription run; crash courses. |
| Fri 27 | rehearsals, backup video, approval PDFs, declaration, slides PDF, demo_reset; no pushes after. |
| Sat 28 | tag, submit, demo, viva. Don't run the evaluation before the demo. |

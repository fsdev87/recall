# Status (23 November 2026, evening)

**The backend is built, deployed and checked live. The evaluation is not finished, the labels are not
human-verified, and the frontend is still a skeleton page.**

## URLs

| | URL | state |
|---|---|---|
| API | https://recall-api-ojmv.onrender.com ([docs](https://recall-api-ojmv.onrender.com/docs)) | live and healthy on the latest backend commit, deploys on push |
| Frontend | https://recall-six-pearl.vercel.app | live, shows only the skeleton page |
| Database | Supabase Postgres, Singapore | revision `0001_v2`, row-level security on every table |

**The API has no login. Anyone with the URL can read, export and delete the demo data and approve writes
to the test calendar. Use synthetic data only.**

## What works end to end, against SPEC section 3

"Deployed" means checked on the live URL. "Live" means checked from a laptop on the real database, Gemini
and test calendar. "Tests" means automated tests with fake providers.

| id | feature | backend | how it was checked | screens |
|---|---|---|---|---|
| F1 | Capture: voice, text, edit with diff | done | deployed (text, synthetic voice), live (edit) | none |
| F2 | Extraction, review, commit | done | deployed | none |
| F3 | Identity, merge, split | done | deployed (seed with two Hamzas), live (merge, split) | none |
| F4 | Source-grounded Q&A | done | deployed (4 question shapes), live (14 reference questions) | none |
| F5 | Screenshots | done | deployed (upload and read), live (poster to approved event, recipe with none) | none |
| F6 | Commitments, reminders, approvals | done | deployed (approve writes one event), live (update, delete) | none |
| F7 | Weekly reflection email | A4, not started | | |
| F8 | Profiles and timeline | basic, done | live | none |
| F9 | Corrections and conflicts | done. Matching "I sent it" inside an entry is weak (3 of 6) | live, tests | none |

Never tried: a real human voice recording, and corrections on the deployed API.

**Estimated completion** (a judgement):

| part of A3 | weight | done | contributes |
|---|---|---|---|
| Backend and AI pipelines | 55% | about 95% | 52 |
| Frontend screens (SPEC section 8) | 30% | about 2% (skeleton, typed client) | 1 |
| Evaluation and verified data | 15% | about 65% | 10 |
| **A3 overall** | | | **about 63%** |

A3 is 65 to 70 percent of the whole product, so the whole product is at **about 40 to 45 percent**. The
backend alone is close to complete for A3. What moves the number most is the frontend.

## Tests and live checks

| check | result |
|---|---|
| Backend test suite (`pytest`) | 573 passed, and green in CI on Python 3.11 |
| Functional API tests (every endpoint group, R1 to R9) | 41 of 41 |
| `seed.py` on the deployed API | 17 of 17 |
| `verify_p3.py` (conflicts, corrections, calendar) | 18 of 18 |
| `verify_p4.py` (14 reference questions + no memory change) | 15 of 15 |
| `verify_p5.py` (poster, ticket, recipe, both engines) | all passed |
| `verify_postgres.py` (remaining endpoints) | 15 of 15 |
| `e2e_live.py` (text, review, commit, ask, suggestion, approve) on the deployed URLs | 17 of 17 |
| `smoke_voice.py` on the deployed API | 6 of 6 |
| Frontend typecheck and build | passed |

The two end-to-end runs on 22 and 23 November were answered by the fallback model, because the main
model's daily quota was used up by the evaluation.

## Evaluation summary

Full tables are in [eval/results/results.md](eval/results/results.md), slides in
[eval/slides/eval_results.pptx](eval/slides/eval_results.pptx). **All labels are AI-drafted and unverified,
and the same AI wrote the rules and the texts, so treat every number as an upper bound.**

On the shipped model or on code alone:

| component | baseline | ours | n | run |
|---|---|---|---|---|
| Dates, accuracy | 54.7% dateparser | **96.4%** | 139 | complete |
| Identity, F1 | **0.969** exact match | 0.865 (the baseline wins) | 129 | complete |
| Identity, wrong merges | 2.3% | **0%** | 129 | complete |
| Extraction, F1 | 0.975 zero-shot | **0.987** | 100 | complete |
| Commitments missed | | **1 of 47** | 100 | complete |
| Suggestions, precision / recall | | **1.000 / 0.964** | 100 | complete |
| Events without approval, duplicate events | | **0, 0** | 100 | complete |
| Screenshots, every field right | 90% OCR + LLM | **92%** (nearly equal) | 50 | complete |
| Q&A, agent accuracy, all types | not run | **98.8%** (85/86) | 86 of 100 | incomplete |
| Q&A, hallucination on unanswerable | | **0%** | 18 | incomplete |

Interim, on `gemini-3.1-flash-lite`, **not the shipped system**:

| component | baseline | this model | n |
|---|---|---|---|
| Corrections, right fact and value | | 25 of 25, 0 duplicates | 25 |

Not run yet:

- transcription (no recordings yet);
- Q&A questions 87 to 100, and the SQL-only and RAG-only baselines, so **we cannot yet claim that the
  agent beats them**;
- corrections on the shipped model (the quota ran out first).

Biggest problems found:

- questions take 12.9 s at p50 and 34.9 s at p95 (from Pakistan);
- on mixed questions the router picks the labelled route 43% of the time (answers were still right);
- event type is right 81% of the time, and meeting counts depend on it;
- "done" inside an entry is matched to its commitment half the time;
- date gaps: "X after next", "two Xs from now", "Hafte" as Saturday;
- "Madam Sana" in a question doesn't pick between two Sanas.

These were left unfixed on purpose: fixing and rescoring on the same test set would be tuning on test.

## Blockers

Details are in [BLOCKERS.md](BLOCKERS.md).

- **B1** Vercel Hobby won't auto-deploy commits by anyone but the account owner from a private repo.
  The owner runs `deploy_vercel.py deploy`, moves the project, pays for Pro, or makes the repo public.
- **B2** Gemini's free tier allows 500 calls a day per model and the evaluation needs about 1,400. Rerun
  on later days (it resumes) or use a paid key (roughly one or two US dollars).
- **B3** Three final checks were not run after a permission denial: a wording fix on slide 7 that currently
  overclaims, deck schema validation, and rendering the guide's diagrams. The Docker image's contents
  were also never inspected.

## Decisions the team should look at

- **D38:** "my cousin Hamza" asks instead of auto-linking (differs from SPEC 6.4).
- **D48:** two meetings each logged on their own day are not a conflict.
- **D51:** an update suggestion creates the event if none exists yet.
- **D55:** `list_meetings` lists every kind of event. Counts still use meetings only.
- **D59:** RapidOCR stands in for Tesseract.
- **D68:** the app falls back to `gemini-3.1-flash-lite` when the daily quota is gone. This changes which
  model answers users on such days. Set `GEMINI_FALLBACK_MODEL` to the same value as `GEMINI_MODEL` to
  switch it off.

## What people must do now

Run commands from the repo root with the backend virtual environment active
(`backend\.venv\Scripts\Activate.ps1` on Windows).

1. **Both: label the overlap blind first.** Follow `eval/datasets/verify/overlap_items.md` and fill your
   own CSV in that folder. Don't read VERIFY.md's gold or each other's file before finishing.
2. **Run kappa** and discuss disagreements:
   ```bash
   python eval/scripts/kappa.py
   ```
3. **Hand-verify labels** with [VERIFY.md](eval/datasets/VERIFY.md): Mustafa personas 1 to 4, Aleena 5
   to 8. Fix the sources in `eval/generate/`, never the generated files, then:
   ```bash
   python eval/generate/build.py
   ```
4. **Rerun the evaluation after the label fixes**, once after each quota reset (13:00 in Pakistan) until
   `results.md` says neither INCOMPLETE nor interim. About two more days remain (Q&A baselines and
   corrections), up to two hours a run. It
   spends that day's quota, so not just before a demo.
   ```bash
   python eval/scripts/run_eval.py all
   ```
   ```bash
   python eval/slides/make_slides.py
   ```
5. **Record the audio**, 30 notes each, following `eval/datasets/transcription/scripts_mustafa.md` and
   `scripts_aleena.md`, into `eval/datasets/transcription/audio/`. Then run one of:
   ```bash
   bash eval/scripts/run_after_recordings.sh
   ```
   ```powershell
   powershell -File eval/scripts/run_after_recordings.ps1
   ```
6. **Update the numbers** in section 6 of `docs/UNDERSTAND.md` from the new `results.md`.
7. **Build the frontend** against `frontend/lib/api.ts` and [API_CHANGES.md](API_CHANGES.md), and decide B1.
8. **Decide B3**, and read [docs/UNDERSTAND.md](docs/UNDERSTAND.md), then
   [docs/CODE_TOUR.md](docs/CODE_TOUR.md), before the viva.

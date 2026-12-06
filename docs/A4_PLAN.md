# Assignment 4 plan

Written on 6 December 2026 by Claude Code, after the planning chat was lost.

**Sources:**
- the A4 brief and the A4 marking rubric (PDFs from the course, in the user's Downloads);
- the two approval emails in `docs/submission/`, which are the only feedback on A3;
- the approved proposal;
- SPEC.md;
- `eval/results/results.md`;
- the repository itself.

**Not in any source:**
- the deadline and the demo slot;
- the marks per criterion (the brief says they are announced separately). The rubric gives a total of 100.

## Where A3 ended

- **Submitted version:** tag `a3-final` (`f7f2f50`). `a3-submission` (`9d99746`) is an earlier, incomplete
  snapshot. From now on `main` moves on.
- **Built and deployed:** F1 to F6 full, F8 basic, F9 mostly. The app is on Vercel, the API on Render, and the
  database on Supabase Postgres with pgvector.
- **Missed targets, disclosed:**
  - Urdu WER is 66% (target 15%);
  - Q&A p95 is 40.6 s (target 8 s);
  - code-mixed speech was not evaluated;
  - marking a commitment done from an entry is right 5 times in 10.
- **Checked on 6 December:**
  - git history has no secrets: the only pattern hit is the placeholder in `.env.example`, and no `.env` file
    was ever committed;
  - Aleena has 26 commits and 5 merged PRs.

## Rubric matrix

Status: **Full**, **Partial** or **Missing**, judged against the rubric's full-marks wording. Owner:
**C** = Claude Code, **H** = a person (Mustafa or Aleena).

### Stage A: eligibility (no marks, but blocking)

| Check | Status | What's needed | Owner |
|---|---|---|---|
| A1 Track and scope | Partial | Pure Product was approved. Any scope change (agent → RAG-only, deferring X1–X4) must be agreed with the supervisor: draft the email (C), send it (H) | C + H |
| A2 Submission complete | Missing | every document below | C |
| A3 Access | Partial | instructor access to the repo (H); the deployed app reachable during the evaluation period (keepalive exists) | H + C |
| A4 Team present | n/a | **both members at the demo, or that member scores zero** | H |

### Stage B: product completeness (20)

| Checkpoint | Marks | Status | Gap | Owner |
|---|---|---|---|---|
| B1 Core features | 8 | Partial | Table 3 of the approved proposal marks F1–F9 as core, so their A4 items count: **F7 weekly reflection email (missing)**, F8 richer profiles, F3 LLM identity hints, F4 "what did I originally say", F5 more screenshot categories, F6 reminder notifications, F9 polished corrections and better "done" matching | C |
| B2 End-to-end integration | 5 | Partial | the proposal also names authentication, file storage and the Gmail API. Needed: login with per-user data rules (RLS), audio and images in Supabase Storage, F7 through Gmail | C (H for Gmail credentials) |
| B3 Feedback and scope changes | 3 | Partial | a table mapping every point in both approval emails to where it is handled. Open points: **code-mixed WER reported separately** (TA point 1), access permissions, encryption, deletion (instructor), weekly reflection rules (instructor). Scope changes agreed with the supervisor (A1) | C + H |
| B4 Robustness in use | 4 | Partial | show errors, invalid input and failed AI or API calls handled with fallbacks or review. Check every failure path in the UI; add retry or fallback where a model call can fail | C |

### Stage C: engineering and deployment (14)

| Checkpoint | Marks | Status | Gap | Owner |
|---|---|---|---|---|
| C1 Git repository | 2 | Partial | branches and PRs exist for the frontend, but late A3 work went straight to main. **From now on every major change goes through a branch, a PR and green CI.** The commit history must come from every member (see "Contribution") | C + H |
| C2 Containerisation | 3 | Partial | there is no frontend Dockerfile, and compose starts only the backend. Add a frontend Dockerfile and a compose file that starts the frontend, the backend and a local Postgres with pgvector (migrations on start) in one command, with `.env.example` | C |
| C3 Configuration and secrets | 2 | Full | environment-based configuration, and the history is clean. Keep it that way | C |
| C4 CI/CD and testing | 3 | Partial | backend tests and the frontend build run in CI; Vercel and Render deploy on push. Add a frontend or end-to-end smoke test, and the compose build in CI | C |
| C5 Public deployment | 2 | Full | keep it up during the evaluation period (the Render free tier sleeps; keepalive exists) | C |
| C6 Observability | 2 | Full | the `calls` table logs model, prompt version, latency, tokens, cost and ok/error. The proposal named Langfuse, so explain the change in the documents | C |

### Stage D: extensive AI evaluation (20)

| Checkpoint | Marks | Status | Gap | Owner |
|---|---|---|---|---|
| D1 Datasets | 3 | Partial | ≥ 100 per main component. Transcription (50), screenshots (50) and corrections (25) are below that: expand them (FLEURS clips are cheap) or justify the size. F7 needs its own test set. **The labels are AI-made**; the instructor asked for "independently verified labels", so a human spot-check would help (H) | C + H |
| D2 Metrics | 3 | Full | add F7 metrics and RAG retrieval metrics (Recall@K, MRR), which the brief suggests for RAG | C |
| D3 Alternatives | 4 | Partial | comparisons exist for every component. **Decide agent vs RAG-only** (by our own rule RAG-only wins: equal accuracy, faster, cheaper). The cloud vs local extraction comparison was promised to the instructor | C + H decides |
| D4 Error analysis | 2 | Full | extend it to F7 and the new items | C |
| D5 Robustness and safety | 3 | Partial | injection and unanswerable questions are covered. Add out-of-scope and noisy inputs (typos, very long or empty entries, irrelevant screenshots). Noisy *audio* needs care: no TTS or synthetic audio | C |
| D6 Human evaluation | 3 | **Missing** | **at least two people** rate a sample of generated text (Q&A answers and F7 reflections) against written criteria; report their agreement; check the LLM judge against their ratings. Claude builds the rating sheet and the scripts; **Mustafa and Aleena do the rating** | C builds, **H rates** |
| D7 Performance and cost | 2 | Partial | measure p50, p95, cost and failure rate from **production** `calls` rows on Render, not from the laptop. Fix the agent latency or explain it | C |

### Stage E: Pure Product written work and evidence (25)

| Checkpoint | Marks | Status | Gap | Owner |
|---|---|---|---|---|
| E1 System description | 4 | Missing | demonstration paper, 4 to 6 pages, IEEE or LNCS template, PDF plus LaTeX source (pdflatex is installed) | C |
| E2 AI components and evaluation | 4 | Missing | in the same paper | C |
| E3 Demonstration scenario and writing | 4 | Missing | in the same paper. **Check every reference exists before it is cited**: fake references can zero the written work | C |
| E4 Product evaluation report | 8 | Partial | functional test cases and pass rate, the full AI evaluation, performance and cost, safety tests, presented with evidence. Mostly a repackaging of `results.md` and the functional tests | C |
| E5 Product documents | 5 | Partial | a PRD (users, features, acceptance criteria), API documentation (export FastAPI's OpenAPI and add a reference page), and a user guide with a deployment runbook | C |

### Stage F: shared documentation and pitch (10)

| Checkpoint | Marks | Status | Gap | Owner |
|---|---|---|---|---|
| F1 README | 1 | Partial | add running with Docker Compose, the current status and the A4 links | C |
| F2 Architecture document | 2 | Partial | a standalone document: diagram, components and responsibilities, data model, and an AI vs deterministic table (diagrams exist in `docs/proposal/diagrams/`) | C |
| F3 AI card | 2 | Missing | per AI component: model and version, purpose, data, results, limitations, risks, safeguards | C |
| F4 Investor pitch | 5 | Missing | 8 to 10 slides, about 5 minutes: problem, solution, demo, market, business model, costs, competition, team, funding ask; **the updated Lean Canvas as an appendix** (A3 version: proposal Table 14). Claude builds the slides; the team rehearses | C + H |

### Stage G: demonstration and viva (11)

| Checkpoint | Marks | Status | Gap | Owner |
|---|---|---|---|---|
| G1 Demonstration | 3 | Partial | update DEMO.md for A4: main workflows and **at least two failure cases** shown live; every member presents a part; timed | C writes, H presents |
| G2 Individual viva | 8 each | n/a | each member explains the architecture, AI, evaluation, written work and **their own code**; update VIVA_SPLIT.md and study it | H |

### Deductions to avoid

| Risk | Status |
|---|---|
| Thin API wrapper | safe: extraction, code-resolved dates, identity rules, SQL tools, an approval-gated calendar |
| AI used for deterministic work | safe so far. In F7, counts, dates and "last seen" must come from code; the LLM only writes the wording |
| Unverifiable results or references | results re-run offline with `rescore.py`; **check every reference before the paper** |
| Exposed secrets | clean on 6 December |
| Missing AI tool declaration | update `ai_tool_declaration.md` for A4 |
| Low individual contribution | see below |

## Contribution (read this)

The rubric marks each member's viva on "their own code" and may adjust individual marks by contribution.
Claude never commits as Aleena or presents AI work as a person's. Aleena's A4 contribution has to be real: her
own PRs or reviews from her own account (F7 was her lead in the proposal), her ratings for D6, and her part of
the demo and pitch. Both members must understand the parts they present.

## Order of work

1. **Now:**
   - find the deadline and the demo slot (Classroom or the instructor) (H);
   - draft the supervisor email on scope changes (C), send it (H);
   - build the feedback traceability table (C);
   - switch to branches and PRs (C).
2. **F7 weekly reflection and the human rating kit** (C), so the two of you can start rating early (H).
3. **Auth with RLS, Storage, and one-command Docker Compose with a local database** (C). Migrations go forward
   only; ask before touching the live database; the demo user and `demo_reset.py` keep working.
4. **The other core items** (F3, F4, F5, F6, F8, F9 A4 parts) and B4 robustness (C).
5. **Evaluation:**
   - expand the datasets to 100 or justify them;
   - add the F7 eval and RAG retrieval metrics;
   - decide agent vs RAG-only;
   - fix or explain latency;
   - measure production metrics;
   - add the noisy and out-of-scope tests;
   - compute agreement once the ratings are in (C).
6. **Documents:** demonstration paper (LaTeX), product evaluation report, PRD, API docs, user guide and runbook,
   README, architecture document, AI card, pitch with the Lean Canvas, AI tool declaration, self-evaluation
   form (C).
7. **Final:**
   - run the final evaluation (C);
   - rehearse the demo with two failure cases (H, C checks);
   - study the viva (H);
   - fill in and sign the self-evaluation form (H).

## Decisions only the team can make

- **Agent or RAG-only for Q&A.** A change needs the supervisor's agreement.
- **Paid API tier.** The free Gemini quota (450 a day for the evaluation) limits how much can be re-run.
- **Gmail account for F7.** Send only to the team's own inbox.
- **Code-mixed speech test.** No TTS is allowed, so either the team records real code-mixed clips, or we find a
  public code-mixed corpus.
- **Extended features X1–X4** (gifts, local mode, family sharing, Urdu models). The instructor allowed deferring
  local mode. Do them only after every core item is done.

## Working rules (from A3; still apply)

- **Secrets:** never print, log or commit the values in `backend/.env`, `deploy.env` or the service account
  JSON. Scripts may load them, and mask them in output.
- **Live database:** `.env` points at the live database. Never drop or truncate tables or run
  `alembic downgrade`. Only delete data of the demo user or eval personas.
- **Demo user:** touched only through `backend/scripts/demo_reset.py`.
- **Calendar:** writes go only to the test calendar (`GOOGLE_CALENDAR_ID`).
- **Git:** never force-push or move a tag; pull with rebase before every push.
- **Audio:** no TTS or synthetic audio in any evaluation.
- **Honest disclosure:** never present AI work as human work.
- **Gemini keys:** the eval key (`GEMINI_EVAL_API_KEY`) is for the evaluation only and the app key
  (`GEMINI_API_KEY`) for the app only, with no failover between them.
- **Test sets:** no accuracy tuning on the test set.
- **Records:** decisions go in SPEC.md Decisions (the next is D88); anything stuck goes in BLOCKERS.md.

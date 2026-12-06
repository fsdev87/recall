# Self-evaluation, Assignment 4 (draft)

**Drafted by Claude Code. Mustafa and Aleena fill in the marks, edit the evidence if they disagree, and sign.**
The criteria follow the A4 rubric as summarised in [docs/A4_PLAN.md](../A4_PLAN.md); the marks per criterion
come from the course sheet (A4_PLAN lists the ones it knows). Copy this into the course's own form if there is
one.

## Stage A: eligibility (no marks, blocking)

| check | evidence | met? (yes/no) |
|---|---|---|
| A1 track and scope | Pure Product, approved 22 Nov; scope changes in [SUPERVISOR_EMAIL.md](SUPERVISOR_EMAIL.md) (sent on: ____) | |
| A2 submission complete | paper PDF + LaTeX, evaluation report, PRD, API docs, user guide, runbook, README, architecture, AI card, pitch, declaration, this form | |
| A3 access | repository access for the instructor (given on: ____); app live at recall-six-pearl.vercel.app, keep-alive until 15 Jan 2027 | |
| A4 team present | both at the demo | |

## Stages B–G

| criterion | marks | our mark | evidence |
|---|---|---|---|
| B1 core features | 8 | | F1–F9 built, including F7 weekly reflection and the A4 parts of F3–F6, F8, F9 (README, PRD) |
| B2 end-to-end integration | 5 | | accounts (D89), stored files (D88), Google Calendar with approval, scheduled jobs; F7 email over SMTP instead of the Gmail API |
| B3 feedback and scope changes | 3 | | [FEEDBACK_TRACEABILITY.md](FEEDBACK_TRACEABILITY.md): 27 points mapped; gaps stated (code-mixed WER, AI-made labels) |
| B4 robustness in use | 4 | | retry for failed entries, quota and waking messages, validation with one retry, robustness eval (report §4) |
| C1 git repository | 2 | | branches and PRs (#8–#15 and the A4 PR), commits from both members |
| C2 containerisation | 3 | | `docker compose up`: frontend, backend, local Postgres with pgvector |
| C3 configuration and secrets | 2 | | environment configuration; no secret in git history |
| C4 CI/CD and testing | 3 | | GitHub Actions: 610 backend tests, frontend build, compose build; auto-deploy of `main` |
| C5 public deployment | 2 | | Vercel + Render (Oregon) + Supabase |
| C6 observability | 2 | | `calls` table (model, prompt version, latency, tokens, cost, ok/error); production stats |
| D1 datasets | 3 | | 100+ per main text component; 50/50/25 for transcription, screenshots, corrections (justified); labels AI-made and AI-verified |
| D2 metrics | 3 | | per component, plus Recall@K/MRR and F7 metrics |
| D3 alternatives | 4 | | a baseline for every component; agent vs SQL vs RAG (D91) |
| D4 error analysis | 2 | | report §7 |
| D5 robustness and safety | 3 | | injection 0/8, unanswerable 0% hallucination, noisy/irrelevant/out-of-scope (report §4) |
| D6 human evaluation | 3 | | two raters, kappa between them and against the judge (report §8); **only if both sheets are rated** |
| D7 performance and cost | 2 | | laptop and production p50/p95, cost per request; 8 s target missed and explained |
| E1–E3 demonstration paper | 12 | | `docs/a4/paper/recall_demo.pdf` (IEEE, 4–6 pages), references checked |
| E4 product evaluation report | 8 | | [EVALUATION_REPORT.md](EVALUATION_REPORT.md) |
| E5 product documents | 5 | | PRD, API.md + openapi.json, USER_GUIDE, RUNBOOK |
| F1 README | 1 | | README with Docker, status, A4 links |
| F2 architecture document | 2 | | [ARCHITECTURE.md](ARCHITECTURE.md) |
| F3 AI card | 2 | | [AI_CARD.md](AI_CARD.md) |
| F4 investor pitch | 5 | | `docs/a4/pitch/Recall_pitch.pptx`, 10 slides + Lean Canvas |
| G1 demonstration | 3 | | [DEMO.md](../DEMO.md), two live failure cases, both present |
| G2 individual viva | 8 each | | [VIVA_SPLIT.md](../VIVA_SPLIT.md) |
| **total** | **100** | | |

## Contribution

| member | what they did in A4 (in their own words) |
|---|---|
| Mustafa Faraz | |
| Aleena Babar | |

AI use is declared in [AI_TOOL_DECLARATION.md](AI_TOOL_DECLARATION.md).

Signed: ______________________ Mustafa Faraz (23I-0631)     ______________________ Aleena Babar (23I-0628)

Date: ____________

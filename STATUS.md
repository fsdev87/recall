# Status (6 December 2026, evening): A4

A4 is due **6 December 2026, 11:59 PM**. The A3 status of 27 November is in git history (`git log -- STATUS.md`).
All work below was done by Claude Code sessions on Mustafa's and Aleena's laptops, as declared in
[docs/a4/AI_TOOL_DECLARATION.md](docs/a4/AI_TOOL_DECLARATION.md). What only people can do is at the end.

## URLs

| | URL | state |
|---|---|---|
| App | https://recall-six-pearl.vercel.app | accounts on; demo account in `deploy.env` |
| API | https://recall-api-us.onrender.com (`/health`, `/docs`) | Render, Oregon (D92); the Singapore service is suspended |
| Database | Supabase Postgres | migration `0002_a4` |

## Done for A4

| area | result |
|---|---|
| Features | accounts (D89), stored files (D88), retry for failed entries, F3 identity hint, F4 fact history, F5 more screenshot categories, F6 notifications, F7 weekly reflection, F8 person overview, F9 better "done" matching |
| Engineering | Docker Compose (frontend, backend, local Postgres), CI, 610 backend tests pass, 41/41 functional |
| Evaluation (new) | retrieval (hybrid Recall@5 1.00), F7 reflection (40 weeks, 100% coverage, 0 violations), production `calls` stats, robustness (noisy F1 0.978 → 0.750, irrelevant 10/10, out of scope 15/15) |
| Evaluation (re-runs) | reminders after F9: "done" 6/10 (A3 5/10), 0 events without approval; screenshots on `vision_v2`: every field 92%, category 94%; Q&A agent on `agent_v5`: 32/32 on the first 32 of 100 questions, then the daily eval budget ran out (BLOCKERS B4) |
| Documents | [evaluation report](docs/a4/EVALUATION_REPORT.md), [PRD](docs/a4/PRD.md), [API](docs/a4/API.md), [user guide](docs/a4/USER_GUIDE.md), [runbook](docs/a4/RUNBOOK.md), [architecture](docs/a4/ARCHITECTURE.md), [AI card](docs/a4/AI_CARD.md), [feedback traceability](docs/a4/FEEDBACK_TRACEABILITY.md), [paper](docs/a4/paper/recall_demo.pdf), [pitch](docs/a4/pitch/Recall_pitch.pptx), [demo](docs/DEMO.md), [viva split](docs/VIVA_SPLIT.md) |
| Drafts for people | [supervisor email](docs/a4/SUPERVISOR_EMAIL.md), [A4 declaration](docs/a4/AI_TOOL_DECLARATION.md), [self-evaluation](docs/a4/SELF_EVALUATION.md) |

## What people must do (humans only)

See the list at the end of [BLOCKERS.md](BLOCKERS.md) (B5) and the final message of the session that wrote this.

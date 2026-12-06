# AI use disclosure, Assignment 4

**Course:** AI-4009 Generative AI, Assignment 4. **Project:** Recall (Pure Product track).
**Team:** Mustafa Faraz (23I-0631), Aleena Babar (23I-0628).

This adds the A4 work to the A3 declaration (`docs/submission/ai_tool_declaration.md`, signed 28 November
2026), which still applies. In short: **in A4, as in A3, almost all of the code, evaluation scripts and documents
were produced by AI (Claude, through Claude Code) under our direction. Claude Code drafted the demonstration
paper, the evaluation report, the pitch and every other A4 document.** We chose what to build, made the
decisions, rated the human-evaluation sheets ourselves, and present and explain the work. Nothing in the
submission presents AI work as our own manual work.

## Tools

| tool | used for in A4 |
|---|---|
| **Claude Code** (Anthropic), an AI coding agent working in our repository; two sessions, one on each of our laptops | writing the A4 code and tests, the evaluation scripts and runs, the paper and every document, the pitch deck; deploying |
| **Google Gemini** | part of the product (extraction, screenshots, the Q&A agent, identity hints, weekly reflection wording, embeddings) and the LLM judge in the evaluation; not used to write the submission |
| **Groq Whisper** | part of the product (speech to text) |

## Per part

| part | done by Claude Code | done by us |
|---|---|---|
| A4 features: accounts, file storage, retry, F3 hints, F4 fact history, F5 categories, F6 notifications, F7 weekly reflection, F8 overview, F9 matching | wrote all the code and tests; recorded each decision in SPEC.md (D88–D93) | chose the scope, approved the decisions, tested the live app |
| Move of the API to Oregon (D92) | diagnosed the Gemini region refusal, created the new service, repointed the app | owned the Render account, approved the move |
| Docker Compose, CI | wrote them | approved them |
| A4 evaluation: retrieval, F7 reflection, robustness, re-runs of Q&A, screenshots and reminders, production statistics | wrote the scripts and ran them; drafted the error analysis | reviewed the results |
| Human evaluation (D6) | wrote the rating guide, built the two sheets and the scoring script; **never filled in a rating** | **each of us rates our own sheet alone** (if a sheet is not rated by submission, the report and paper say so) |
| Demonstration paper (`docs/a4/paper/`) | **drafted the whole paper**, generated its numbers from the result files, and checked every reference against arXiv or Crossref | reviewed it |
| Evaluation report, PRD, user guide, runbook, architecture, API docs, AI card, feedback traceability | drafted them | reviewed them |
| Investor pitch (`docs/a4/pitch/`) | built the slides and speaker notes from the proposal | rehearse and present it |
| Demo script (`docs/DEMO.md`) | wrote it | **record the audio live** and present the demo |
| Supervisor email (`docs/a4/SUPERVISOR_EMAIL.md`) | drafted it | edit and send it |
| Viva guide (`docs/VIVA_SPLIT.md`) | updated it | study it; answer in the viva |
| Self-evaluation form | drafted the evidence column | fill in the marks and sign |

## What this means for the results

- The test labels are still AI-made and AI-checked (no person labelled data), so accuracy figures are an upper
  bound. The human rating of a sample is the only part judged by people.
- No TTS or synthetic audio was used anywhere. Audio in the demo is recorded by us, live.
- All evaluation data is synthetic or public (FLEURS, CC BY 4.0). No real personal data was given to any AI tool.

Signed:

______________________ Mustafa Faraz (23I-0631)

______________________ Aleena Babar (23I-0628)

Date: ____________

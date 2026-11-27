# AI use disclosure

**Course:** AI-4009 Generative AI, Assignment 3. **Project:** Recall (Pure Product track).
**Team:** Aleena Babar (23I-0628), Mustafa Faraz (23I-0631).

This is a complete account of how AI was used. In short: **almost all of the code, data, evaluation and documents
were produced by AI (Claude, through Claude Code) under our direction. We chose the problem and the design, made
the decisions, approved or rejected what the AI proposed, and present and explain the work.** Nothing in the
submission presents AI work as our own manual work.

## Tools

| tool | used for |
|---|---|
| **Claude** (Anthropic), chat | refining the idea, the feature list and the nine rules; planning the architecture and the evaluation |
| **Claude Code** (Anthropic), an AI coding agent working in our repository | writing the code, the datasets, the evaluation, the documents and the slides; reviewing pull requests; deploying; running the evaluation |
| **gpt-oss-120b** (open-weight OpenAI model, served by Groq) | the independent annotator that checked every dataset label and labelled a blind overlap |
| **Google Gemini** | part of the product (extraction, screenshot reading, the Q&A agent, embeddings) and the LLM judge in the evaluation; not used to write the submission |
| **Groq Whisper** | part of the product (speech to text) |

## Per component and per document

| part | done by Claude / Claude Code | done by us |
|---|---|---|
| Idea, scope, rules (R1 to R9) | refined the wording, proposed options | chose the problem, the scope and every rule |
| Specification (`SPEC.md`) and its decisions | wrote it; recorded each decision with its reason | approved or overrode decisions (for example D38, D74) |
| Backend (FastAPI, database, pipelines, Q&A agent, calendar) and tests | wrote all the code and tests | directed the work, reviewed it, ran and checked the live system |
| Frontend (all ten screens) | wrote all the code; fixed review findings | directed the screens, reviewed them in the browser |
| Deployment and CI (Render, Vercel, GitHub Actions) | set them up and ran them | owned the accounts, approved the setup |
| Evaluation datasets (personas, entries, questions, corrections, screenshots) | **generated all texts and all gold labels** | reviewed samples; set the targets |
| Label verification | an independent model (`gpt-oss-120b`) checked every label; Claude adjudicated each disagreement, all logged in `eval/datasets/VERIFICATION_LOG.md`. The first pass (25 November) kept every label; at our request Claude re-examined the 84 disagreements strictly on 27 November: **3 labels changed** (event types), **8 marked ambiguous** (either reading accepted; the strict scores are reported too), the other 75 kept with the reason written down | **we did not label or verify any item by hand** |
| Label agreement | blind 20% overlap labelled by the independent model; Cohen's kappa between the two AI annotators = **0.820** (agreement 82.6% on 230 labels of 55 items, 26 November 2026; `eval/results/label_agreement.json`) | none |
| Transcription test set | fetched 50 clips of real read speech (25 English, 25 Urdu) from the public Google FLEURS benchmark and evaluated Whisper on them | **we recorded no audio**; no synthetic or TTS audio was used |
| Evaluation code, runs, error analysis | wrote the harness, ran it daily, drafted the error analysis | reviewed the results |
| Proposal (`docs/proposal/`) | wrote the text, tables, diagrams and the cost and funding research | reviewed it; obtained the approvals from the TA and the instructor |
| Slides (`eval/slides/eval_results.pptx`) | generated them from the results | reviewed them; present them |
| Demo script, rehearsal and backup video (`docs/DEMO.md`, `docs/submission/demo_backup/`) | wrote the script, ran an automated rehearsal on the live app and recorded it | will present the live demo |
| Guides (`docs/UNDERSTAND.md`, `docs/CODE_TOUR.md`, `docs/VIVA_SPLIT.md`) and this package | wrote them | studied them; review and present the whole system |

## What this means for the results

- The test texts, their labels and the system's prompts were all written by the same AI. A second model family
  checked the labels, and the agreement between the two is reported. Two AI annotators can share blind spots,
  so the results are an **upper bound** and have **no human ground truth**. We say this in the slides and the
  viva.
- All data is synthetic or public (FLEURS, CC BY 4.0). No real personal data was given to any AI tool.
- The number of each kind of AI call is in the repository: `eval/results/` for the evaluation and
  `eval/datasets/VERIFICATION_LOG.md` for the label checks.

## Our own contribution

We decided what to build and why, approved the design and the major decisions, obtained the approvals, reviewed
the outputs, and will present and answer for every part of the system in the viva.

Signed:

______________________ Aleena Babar (23I-0628)

______________________ Mustafa Faraz (23I-0631)

Date: ____________

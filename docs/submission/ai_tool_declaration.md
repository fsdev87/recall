# AI tool declaration

**Course:** AI-4009 Generative AI, Assignment 3. **Project:** Recall (Pure Product track).
**Team:** Aleena Babar (23I-0628), Mustafa Faraz (23I-0631).

We used AI tools heavily in this assignment, and we declare all of that use here.

## Tools

- **Claude (Anthropic), in the chat app:** refining the idea, the feature list and the rules, and planning the
  architecture and the evaluation.
- **Claude Code (Anthropic), an AI coding agent:** most of the written material in the repository, under our
  instructions and review:
  - drafting the proposal text, its tables and the diagrams;
  - the backend code (FastAPI, database schema, pipelines, Q&A agent, calendar integration) and its tests;
  - the frontend code (all ten screens);
  - drafting the evaluation datasets: personas, entries, questions, screenshots and their first gold labels;
  - the evaluation scripts, the error analysis drafts and the slides;
  - deployment scripts and CI;
  - reviewing our pull requests, the guides (`docs/UNDERSTAND.md`, `docs/CODE_TOUR.md`, `docs/DEMO.md`) and this
    submission package.
- **Google Gemini:** part of the product (extraction, screenshot reading, the Q&A agent, embeddings), and in
  the evaluation as the LLM judge for fuzzy answers (a different model from the one under test). Not used to
  write the submission.
- **Groq Whisper:** part of the product (speech to text). Not used to write the submission.

## What we did ourselves

- We chose the problem, the scope, the rules (review before memory, approval before the calendar, no silent
  identity merges) and every design decision recorded in `SPEC.md`.
- We reviewed the generated code, the datasets and the documents, and ran and checked the live system.
- **The dataset labels were hand-verified by both of us.** Each checked the personas the other did not write.
  We labelled a 20 percent overlap blindly and report Cohen's kappa:
  **[fill in before submitting: pooled kappa = ____, date verified = ____]**.
  The evaluation was rerun on the verified labels.
- Both of us reviewed and can explain every part of the system: backend, AI components, evaluation, frontend
  and business case. `docs/VIVA_SPLIT.md` records how we prepared for that.

## Limits we are aware of

- The same AI drafted the test texts and their first labels, and wrote the prompts. Hand verification reduces
  this bias but does not remove it, so we present the results as an upper bound.
- All data is synthetic. No real personal data was given to any AI tool.

Signed: ______________________ (Aleena Babar) ______________________ (Mustafa Faraz) Date: ____________

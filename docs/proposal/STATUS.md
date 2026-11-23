# Frontend and proposal status (23 November 2026, night)

## Done

### Frontend: all ten screens of SPEC section 8, in four pull requests into main

| PR | Branch | Screens | Checks |
|---|---|---|---|
| [#8](https://github.com/fsdev87/recall/pull/8) | `feat/capture-review` | Capture, Review, nav with Inbox badge, shared UI | build and deploy green |
| [#9](https://github.com/fsdev87/recall/pull/9) | `feat/ask-commitments` | Ask, Commitments, Inbox | build and deploy green |
| [#10](https://github.com/fsdev87/recall/pull/10) | `feat/people-timeline` | People, profile, Timeline, entry detail | build and deploy green |
| [#12](https://github.com/fsdev87/recall/pull/12) | `feat/reminders-conflicts-settings` | Reminders, Conflicts, Settings | build and deploy green |

The PRs are stacked: each builds on the one before it, so **merge them in order #8, #9, #10, #12**.
After each merge the next PR shows only its own commits. PRs #1 to #7 were an earlier split of the
same commits and are closed.

How each screen was checked (production build on localhost against the deployed API):

| Screen | Checked with |
|---|---|
| Capture | Live: a text entry went through; it came back `failed` (quota) and the failure message showed |
| Review | Mocked review data: candidate cards, date unclear, 422 message, link decision and reject in the commit body, success screen, phone width |
| Inbox, Commitments, People, profile, Timeline, entry detail and fact history, Reminders, Settings | Live data |
| Ask | All six answer types with mocked responses (the live Gemini quota was used up) |
| Conflicts | Mocked birthday conflict; edit sends `{resolution: "edited", edit: {...}}` |

Not run on shared demo data on purpose: approve (writes to the test calendar), merge, split, delete
entry, export, delete all. One synthetic test entry was created (#548, "Had chai with Hamza...", failed).

### Proposal (`docs/proposal`, branch `docs/proposal`)

- `proposal.md`, `proposal.docx`, `proposal.pdf` (16 pages): all 13 sections, 19 tables, 4 figures,
  24 references (all real, with links).
- `diagrams/*.mmd` and rendered `*.png` (mermaid-cli): workflow, architecture, Q&A routing, schedule.
- `build_docs.py` rebuilds the docx and pdf: `py docs/proposal/build_docs.py`
  (needs `pip install pypandoc_binary python-docx`; the PDF uses Microsoft Word).
- Section 8.1 has the real numbers from `eval/results/results.md`, labelled as unverified.
- `QUESTIONS.md` lists differences between SPEC, the planning notes and the proposal.

## Needs a human decision

1. The items in `QUESTIONS.md`, especially the latency target (4), A4 dates (5), pricing and A4 leads (6).
2. Funding facts that could not be read on the official page and come from news or guides: the NIC
   Islamabad grant and cohort figures and the Google for Startups tier amounts. Check
   https://nicislamabad.com/apply-now/ and https://cloud.google.com/startup in a browser and correct
   Table 13 if they differ. Groq and Render prices also came from search results.
3. Whether to keep the eight course PDFs out of the repo (they are not committed).

## What people must do

1. **Mustafa: review and merge the PRs in order** #8, #9, #10, #12, then the proposal PR.
2. **Mustafa: let previews reach the API**, or test PRs on localhost (QUESTIONS.md item 8).
3. **Both: one live run of Review and Ask after the quota reset** (13:00 Pakistan time) on the
   production site, with one short text entry: capture, review, confirm, ask one question.
4. **Rebuild the proposal after the evaluation reruns** and update Table 10 (Section 8.1) with the
   verified numbers: edit `proposal.md`, then `py docs/proposal/build_docs.py`.

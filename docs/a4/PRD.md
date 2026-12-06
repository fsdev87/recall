# Recall: Product Requirements Document (A4)

Team: Mustafa Faraz (23I-0631), Aleena Babar (23I-0628). AI-4009 Generative AI, Pure Product track.
Live app: https://recall-six-pearl.vercel.app · API: https://recall-api-us.onrender.com · Spec: [`SPEC.md`](../../SPEC.md)

## 1. Problem

People make small promises and learn small facts all day ("I'll send Ali the notes by Friday", "Ayesha's birthday is on 2 December", "Bilal says Cafe Lantern has the best chai"). Most are never written down; the rest are scattered across chats, notes and screenshots. Journals keep text but cannot answer exact questions; calendars need every reminder typed in; chatbots with memory keep a loose summary but cannot say exactly when something happened, count meetings, or show where an answer came from.

## 2. Users

| Persona | Need | What they do in Recall |
|---|---|---|
| **University student** (primary), speaks English and Roman Urdu | remember promises to classmates, family dates, who recommended what | voice notes after class, screenshots of event posters, asks "what do I owe and by when?" |
| **Young professional** | keep track of commitments and people met at work and socially | typed notes, commitments dashboard, calendar reminders |
| **Busy parent** (later) | family dates and plans | weekly reflection email, reminders |

Out of scope users: shared family accounts, clinical or emotional journaling (Recall never infers feelings).

## 3. Product principles (from SPEC §2)

AI proposes, code decides, the user confirms (R1, R2). No calendar write without approval (R3). Every fact keeps its source and history (R4). No silent identity merge (R5). Conflicts are shown, never auto-resolved (R6). Answers are grounded and cite entries, or say "I don't know based on your entries" (R7). Text in entries is data, never instructions (R8). Deletion is real (R9).

## 4. Features and acceptance criteria

Each criterion is checked by an automated test (backend `pytest`, 610 tests) or by the evaluation (`eval/results/results.md`), named in the last column.

| ID | Feature | Acceptance criteria | Evidence |
|---|---|---|---|
| F1 | Capture by voice, text, screenshot; edit an entry | Voice up to 25 MB (webm, m4a, mp3, wav, ogg) is transcribed; text up to the length limit is stored as written; PNG/JPEG/WebP up to 10 MB detected by bytes, never by name; editing re-extracts and shows a diff | `test_pipeline.py`, `test_screenshots.py`, `test_review.py` |
| F2 | Extraction with review | Every fact is `pending` until confirmed; each fact quotes its source span; tentative plans and wishes are labelled; "Confirm all" blocked while a name is undecided | `test_review.py`; extraction F1 in results.md |
| F3 | Identity resolution | Aliases, honorifics and same-name people; ambiguous names are never linked by the system; **A4:** an optional AI hint that is kept only if its clue is copied from the entry or the candidate's earlier lines | `test_identity.py`, `test_review.py::test_identity_hint_is_checked_and_never_links` |
| F4 | Grounded Q&A | Routes exact/temporal questions to SQL tools and fuzzy ones to search; dates and counts come from code; citations limited to tool results; unanswerable → "I don't know based on your entries"; **A4:** "what did I originally say" answered from fact versions and entry revisions | `test_agent.py`; Q&A accuracy 99% (agent), retrieval Recall@5 1.00 |
| F5 | Screenshots | Event poster, invitation, ticket, **appointment** (A4) suggest a calendar event after review; recipe, note, **receipt**, **contact** (A4), other never do; dates copied as printed and resolved by code | `test_screenshots.py`; screenshot eval |
| F6 | Commitments and reminders | Dashboard tabs (I owe, owed to me, upcoming, overdue, completed); calendar suggestions need approval; **A4:** reminder notifications for overdue, due within 2 days, plans within 1 day, birthdays within 7 days, each stored once | `test_functional.py`, `test_reflection.py::test_notifications_are_stored_once` |
| F7 | Weekly reflection (**A4**) | Built only from confirmed facts of that week; counts by code; every fact cited once with its source; model sentences that add a number, an inference word or a wrong citation are replaced by the template; optional email | `test_reflection.py`; reflection eval (D93) |
| F8 | Timeline and person profiles | Entries newest first with versions; profile with last seen, meetings, dates, wishes, commitments; **A4:** overview counted by code (times met, months, places, often with, coming up, promises kept, next date) | `test_reflection.py::test_richer_profile_is_counted_by_code` |
| F9 | Corrections and conflicts | Manual edits create versions; conflicts shown with both sources; conversational corrections proposed, never applied without approval; **A4:** "done" matching understands past forms, synonyms and Roman Urdu | `test_changes.py` |
| A1 | Accounts (**A4**) | Email + password; each token sees only its own user's data; sign-in throttled; without `AUTH_SECRET` the app is single-user (local, tests) | `test_auth.py` |
| A2 | Storage (**A4**) | Uploads survive redeploys (database or Supabase Storage); names cannot escape the store | `test_storage.py` |
| B4 | Robustness (**A4**) | Failed model or network calls leave a clear `failed` state with **Try again**; reflection never fails (template fallback) | `test_pipeline.py::test_a_failed_entry_can_be_retried` |

## 5. Non-functional requirements

| Area | Requirement | Status |
|---|---|---|
| Privacy | Export all my data; delete all my data; no third-party analytics; secrets never logged | Settings page; `test_functional.py` |
| Security | Every data route filtered by the signed-in user; content is data (prompt-injection tests) | `test_auth.py`; injection 8/8 |
| Latency | Capture to review in seconds; Q&A p50 under 20 s on the free tier | measured, see the product evaluation report |
| Cost | Free tiers only (Gemini, Groq, Supabase, Render, Vercel) | production cost in the evaluation report |
| Languages | English, Roman Urdu and a mix | extraction and Q&A test sets are mixed |

## 6. Out of scope for A4

Shared family memories, a fully local private mode, Urdu-optimised models and gift suggestions (proposal Table 3, "if time permits"). Push notifications on phones (reminders are in-app and by optional email).

## 7. Success metrics

Extraction micro F1 on facts, Q&A accuracy with 0% hallucination on unanswerable questions, retrieval Recall@5, reflection violations shown = 0, human ratings with agreement reported, production p50/p95 latency and cost per entry. Current values are in the product evaluation report (`docs/a4/EVALUATION_REPORT.md`).

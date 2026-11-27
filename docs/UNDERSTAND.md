# Understanding Recall

For a team member who has to explain every part in a viva. Read this, then [CODE_TOUR.md](CODE_TOUR.md),
then open the code. SPEC.md is the source of truth. Its Decisions section (D1, D2, ...) says why.

Contents:
[1 One minute](#1-recall-in-one-minute) ·
[2 Architecture](#2-architecture) ·
[3 Request flows](#3-request-flows-step-by-step) ·
[4 Design choices](#4-why-it-is-designed-this-way) ·
[5 AI components](#5-every-ai-component) ·
[6 Metrics and results](#6-how-every-metric-is-computed-and-what-our-numbers-mean) ·
[7 Database](#7-the-database) ·
[8 Deployment](#8-deployment) ·
[9 Privacy and security](#9-privacy-and-security) ·
[10 Weaknesses](#10-known-weaknesses) ·
[11 Viva questions](#11-forty-viva-questions)

---

## 1. Recall in one minute

Recall is a personal memory assistant. You say, type or screenshot a moment. An AI **proposes** what is in
it: people, events, commitments, wishes, dates. Ordinary code **decides** the things that must be right:
which day "next Friday" is, which Hamza you mean, whether two facts contradict. You **confirm**. Only then
is it memory. Later you ask questions and get answers that cite your own entries, and you approve calendar
reminders one by one.

The sentence to remember: **AI proposes, code decides, the user confirms.**

The nine rules (SPEC section 2) and where each lives:

| rule | in one line | enforced in |
|---|---|---|
| R1 | the model never computes a date, a count or a comparison | `dates.py`, the agent's tools, `run_tool`, `fix_weekdays` |
| R2 | nothing is memory before review | `status = pending`, `review.commit_entry`, `facts.current` |
| R3 | no calendar write without approval | only `routers/suggestions.py` imports the calendar, which refuses unapproved rows |
| R4 | every fact has a source span and a history | `source_span`, `facts.new_version` |
| R5 | no silent identity merge | `identity.decide` never creates or merges, commit refuses unresolved names |
| R6 | conflicts are shown, not settled | `conflicts.detect`, the agent appends both values |
| R7 | answers cite evidence, else "I don't know" | `keep_valid_citations`, `NO_EVIDENCE` |
| R8 | content is data | prompts, read-only tools, the intent fallback is "question" |
| R9 | deletion is real | `deletion.delete_entry`, `privacy.delete_everything` |

## 2. Architecture

```mermaid
flowchart TB
    U([User]) --> FE["Next.js frontend<br/>Vercel"]
    FE -->|HTTPS JSON and files| API["FastAPI backend<br/>Render, Singapore, Docker"]

    subgraph CAP["Capture"]
        W["Groq Whisper<br/>voice to text"]
        X["Gemini: extraction<br/>phrases, never dates"]
        V["Gemini vision<br/>screenshot fields"]
    end

    subgraph CODE["Deterministic code"]
        D["dates.py"]
        I["identity.py"]
        C["conflicts.py"]
        S["suggestions.py"]
        F["facts.py: versions"]
    end

    subgraph ASK["Input box"]
        IC["Gemini: intent"]
        A["Gemini: agent<br/>function calling"]
        T["Read-only tools<br/>SQL and hybrid search"]
        CO["Gemini: choose the fact to correct"]
    end

    API --> W --> X
    API --> V
    X --> D & I
    V --> D
    D & I --> P[("pending facts")]
    P -->|user reviews and commits| M[("confirmed memory<br/>Supabase Postgres + pgvector")]
    M --> C & S
    F --- M

    API --> IC
    IC -->|question| A <--> T
    T --- M
    IC -->|correction| CO --> PC["proposal"]
    PC -->|user confirms| F

    S --> SG["calendar suggestion"]
    SG -->|user approves| GC["Google Calendar<br/>test calendar"]
```

The same diagram as an image, for slides or if Mermaid doesn't render: [diagrams/architecture.png](diagrams/architecture.png).

Boxes that call a model: Whisper, extraction, vision, intent, agent, choose-the-fact, and embeddings
(inside search and conflict checking). Everything else is plain code.

Two arrows need a human: **pending to confirmed** and **suggestion to calendar**.

## 3. Request flows, step by step

### 3.1 Type an entry (F1, F2)

1. `POST /entries/text` reaches `routers/entries.py: create_from_text`.
2. `_create` saves the entry as `processing` and commits, so the text can never be lost.
3. `ingest.process_entry` calls `extract.extract`:
   - system prompt = `extract_v3_zero.md` + `extract_v3_examples.jsonl` (`system_prompt`);
   - Gemini returns JSON for the `Extraction` schema;
   - Pydantic checks it against the text: every span, name and phrase must be a substring;
   - invalid: one retry with the error. Invalid twice: the entry is `failed` and the raw output is kept.
4. `ingest.store_candidates`:
   - `dates.resolve(phrase, recorded_at, direction, anchors)` for each date. Direction is past for
     happened events, future for plans and commitments;
   - `event_modality` turns a hedged "planned" into "tentative";
   - `_store_mentions` asks `identity.decide` about each name and records candidates and links.
5. `audit.record("entry.extracted")` keeps the raw extraction. The entry becomes `review`.
6. `embed_entry` stores a 768-dimension vector. The response is the entry with pending facts.

### 3.2 Speak an entry

Same, with one step first: `create_from_voice` saves the audio and `transcribe.transcribe` sends it to
Groq Whisper. The transcript becomes `raw_text`. Silence gives `failed`.

### 3.3 Review and commit (F2, F3)

1. `GET /entries/{id}/review` calls `review.build_review`. It decides names again
   (`resolve_mentions`), because another entry may have created "Ali" since. It adds each candidate's last
   seen and a snippet, the date resolutions and what will create suggestions.
2. `POST /entries/{id}/commit` calls `review.commit_entry`, in **one transaction**:
   - lock the entry, reject what was rejected;
   - `_decide_people`: accept auto links and new people. An unresolved name a kept fact needs is a 422;
   - `_link_people`: point facts at the people;
   - edits become new versions (`facts.new_version`), then `facts.confirm`;
   - the entry becomes `committed`.
3. `changes.after_commit`, still in that transaction: `conflicts.detect`, `suggestions.sync`,
   `corrections.propose_status_updates`.

### 3.4 Which Hamza? (F3)

1. `normalise_alias("Hamza bhai")` gives `hamza`.
2. `find_candidates` takes everyone with that alias, plus fuzzy matches at 90 or more (never auto-linked).
3. `decide`:
   - no candidate: `new_person` (a proposal);
   - exactly one exact candidate and no telling new relation: `auto`;
   - otherwise `unresolved`, and the user chooses.
4. Context (relation, honorific, who else is mentioned, places) only **orders** the cards.
5. `people.merge` and `people.split` fix mistakes later and move every fact.

### 3.5 Ask a question (F4)

1. `POST /ask` calls `conversation.respond`. `intent.classify` runs on a second thread **at the same time**
   as the agent's first model call, because neither needs the other (D78).
2. `agent.answer_question` gives Gemini the tool declarations and `agent_v4.md`. After its first reply it
   waits for the label: a correction stops here, having cost one unused model call and no tool.
3. The first reply must be a tool call. The calls of one reply run at once, each on its own read-only
   database session; one refused because it needed an earlier call's result runs again after it, so the
   outcome is the same as one at a time. For each call `run_tool` checks the arguments:
   - `resolve_time_range` only takes words copied from the question, and code returns the dates;
   - any date must be one that tool returned, any person id one a tool returned.
4. An ambiguous name stops everything: code answers "Which Hamza: ...?" with options (R5).
5. At most five calls. Then the model writes the answer with `[entry:ID]` markers.
6. Code checks it: drop citations no tool returned, no valid citation means "I don't know", fix weekdays,
   mark `partial` if a gap is admitted, append both values if it touches an open conflict.
7. `log_route` writes the route, the tools and the latency to `calls`.

### 3.6 Correct it by talking (F9)

"That meeting was on Wednesday, not Tuesday":

1. `intent.classify` says `correction`.
2. `corrections.propose` resolves names, then `find_facts` lists current facts (read-only).
3. Gemini (`correct_v2.md`) returns a fact id from that list, a field, the new words and the old words.
4. Code checks: the id was offered, the new words are in the message, the old value really is a Tuesday.
   `patch` works out the date (the Wednesday beside that Tuesday).
5. A `pending_corrections` row is saved. **Nothing has changed yet.**
6. `POST /corrections/{id}/apply` calls `corrections.apply`, then `changes.apply_edit`: a version 2, the
   old row `superseded`, an audit row, the old suggestion `stale`, a new `update` suggestion.

### 3.7 Screenshot (F5)

1. `create_from_screenshot` checks the bytes are PNG, JPEG or WebP and saves the file.
2. `screenshots.process` calls `vision.read`: category, title, date text, time text, venue, all text.
3. `resolve_printed` and `resolve_printed_time` resolve against the upload time.
4. Review shows the image beside one `screenshot_item`.
5. On commit, `screenshots.confirm_event` makes a planned event and a place, for posters, invitations
   and tickets only. A recipe gets neither, so no suggestion.

### 3.8 Calendar (F6)

1. `suggestions.sync` creates rows only for what `qualifies`. Never tentative, wishes or unclear dates.
2. `POST /suggestions/{id}/approve` calls `approve_suggestion`: lock the row, mark it approved, call
   `calendar.apply_suggestion`, save the event id, mark it created.
3. The event id is a hash of the fact's first version. A retry collides (HTTP 409) and updates instead.
4. A changed fact makes the suggestion stale and offers an update. Both need approval.

### 3.9 Dashboard, profile, inbox

Plain SQL over `facts.current`: `routers/commitments.py: dashboard`, `routers/people.py: get_person`,
`routers/inbox.py: inbox`. No model is called.

### 3.10 Edit, delete, export

- Edit text: `revision.edit_entry` keeps a revision, extracts again and shows added, changed, removed.
- Delete: `deletion.delete_entry` removes facts, mentions, proposals, audit copies, orphaned people and
  learned nicknames, and offers delete suggestions for calendar events.
- `GET /export` returns everything as JSON without vectors. `DELETE /me/data` removes everything.

## 4. Why it is designed this way

### AI versus code
Models are good at reading messy language and bad at arithmetic that must be exact. So the model returns
the phrase "next Friday" and `dates.py` returns the day. That makes dates testable without spending quota,
identical on every run and explainable: every result names the rule that produced it (`method`).

### Review before memory
A wrong fact in a memory assistant is worse than a missing one, because you will trust it months later.
Pending facts are invisible to answers, dashboards and profiles. Review also yields correct identity
decisions for free: the user's answer teaches the alias.

### Identity resolution by rules plus the user
Merging two people silently corrupts every later answer and is hard to notice. A question on the review
screen costs one tap. So code links only when there is one exact match and nothing suggests otherwise.
We prefer asking to guessing. The cost is the share of mentions we ask about, which we measure.

### SQL versus RAG routing
Vector search returns the most **similar** entries. It cannot count, take a maximum date or know that a
fact was corrected. "How many times did I meet Asad this month?" needs SQL. "What was that café Sara
liked?" has no column and needs search. So the agent has both, and we evaluate it against each alone.
Search is hybrid because names and codes match by keyword and paraphrases by vector. Reciprocal rank
fusion joins the two rankings without having to make their scores comparable.

### Why function calling, not text-to-SQL
Fixed tools are parameterised, scoped to the user and read-only, and can be unit-tested. Generated SQL
would be an injection surface and could not guarantee "current facts only".

### Calendar approvals
A calendar write is the one action that affects the world outside Recall. It has a single code path, a
test that fails if another file imports it, a status check inside it and an idempotent event id.

### Versions and conflicts
Overwriting loses the evidence. A version chain answers "what did it say before and why did it change?"
(`change_reason`). Conflicts are different from versions: a correction is the user saying which is right,
a conflict is two entries disagreeing with nobody having said. So code shows both and waits.

### Grounded answers
Every answer must cite an entry a tool returned in that question. This is enforced after the model
writes, so it does not depend on the model obeying the prompt.

### Choices about the stack
- **FastAPI + Pydantic:** the LLM schema and the API schema are the same technology.
- **Postgres + pgvector:** facts, full text and vectors in one database and one transaction.
- **Gemini Flash-Lite:** structured output, function calling and vision in one cheap fast model.
- **Groq Whisper:** fast, cheap, good on accented English.

## 5. Every AI component

| component | file | model | prompt | evaluated by | baseline |
|---|---|---|---|---|---|
| Speech to text | `transcribe.py` | `whisper-large-v3` (Groq) | none | WER, CER by language and noise | `whisper-large-v3-turbo` |
| Extraction | `extract.py` | `gemini-3.5-flash-lite` | `extract_v3_zero.md` + `extract_v3_examples.jsonl` | P/R/F1 per type, modality, direction, schema-valid rate | rules without examples |
| Intent | `intent.py` | `gemini-3.5-flash-lite` | `intent_v1.md` | inside the corrections and Q&A evaluations | none |
| Q&A agent | `agent.py` | `gemini-3.5-flash-lite` | `agent_v4.md` | accuracy by type, router, citations, abstention | SQL only, RAG only |
| Correction target | `corrections.py` | `gemini-3.5-flash-lite` | `correct_v2.md` | target accuracy, duplicates | none |
| Screenshot reader | `vision.py` | `gemini-3.5-flash-lite` (vision) | `vision_v1.md` | category and field accuracy | RapidOCR + `ocr_v1.md` |
| Embeddings | `embed.py` | `gemini-embedding-2`, 768 dims | task prefix | through Q&A | BGE-M3 is planned |
| Judge (evaluation only) | `eval/scripts/evallib/judge.py` | `gemini-3.1-flash-lite` | `eval/judge_prompt.md` | human spot check | none |

Not AI, though it might look it: dates, identity, conflicts, suggestions, "last seen", counts,
"next birthday". Dates and identity have their own evaluations against simpler code baselines.

Older prompt files (`extract_v1`, `agent_v1` and so on) are kept as history. Each call logs the version.

## 6. How every metric is computed, and what our numbers mean

Read this with [eval/results/results.md](../eval/results/results.md) open. That file is regenerated by each
run and wins if the two differ.
<!-- sync:stamp -->
The numbers below were synced from the saved runs on 27 November 2026 by `eval/scripts/sync_numbers.py`.
<!-- /sync:stamp -->

### Before quoting any number, know these three things

1. **The labels are AI-made, end to end.** Claude (through Claude Code) wrote the test texts and their
   gold. A second model family (`gpt-oss-120b` on Groq) checked them, and Claude adjudicated every
   disagreement (`eval/datasets/VERIFICATION_LOG.md`). **No person labelled anything.** The same AI also
   wrote the prompts and rules, so high scores here are an upper bound. Say so in the viva.
2. **Some runs are partial.** The free tier allows 500 model calls a day and the evaluation needs about
   1,400 (BLOCKERS.md, B2). `results.md` marks those sections INCOMPLETE. On 23 November extraction,
   reminders and screenshots finished. Q&A (86 of 100, agent only) and corrections did not.
3. **Interim is not ours.** Where the shipped model had no quota left, numbers come from
   `gemini-3.1-flash-lite` with the same prompts and code, and are labelled interim. Never quote them as
   the shipped system's.

### The basic measures

- **True positive (TP):** we found it and it is right. **False positive (FP):** we found something that is
  not there. **False negative (FN):** it is there and we missed it.
- **Precision** = TP / (TP + FP): of what we said, how much is right.
- **Recall** = TP / (TP + FN): of what is there, how much we found.
- **F1** = 2PR / (P + R): high only if both are high.
- **Micro** average: pool all counts, then compute. **Macro:** compute per type, then average.
- **p50 / p95:** half, or 95%, of requests are at least this fast.
- **Cohen's kappa** = (agreement - chance agreement) / (1 - chance agreement). Two annotators who agree 80%
  of the time, where chance alone gives 50%, have kappa 0.6. Above 0.8 is usually called strong. Ours are two
  AI annotators, so kappa shows they are consistent, not that they are right: they can share blind spots.

### Label agreement (two AI annotators, blind overlap)

<!-- sync:agreement -->
Inter-annotator agreement between two AI annotators, on the blind 20% overlap: the drafted gold (Claude) and blind labels from `openai/gpt-oss-120b` on Groq, measured 2026-11-26. No person labelled anything.

| field | n | kappa | agreement |
|---|---|---|---|
| category | 10 | 0.62 | 70% |
| commitment_direction | 20 | 0.92 | 95% |
| event_count | 20 | 0.74 | 90% |
| event_date | 10 | 1.00 | 100% |
| field | 5 | 1.00 | 100% |
| first_due_date | 20 | 0.66 | 75% |
| first_event_date | 20 | 0.83 | 85% |
| first_event_modality | 20 | 0.92 | 95% |
| first_event_type | 20 | 0.67 | 80% |
| has_wish | 20 | n/a | 100% |
| has_yearly_date | 20 | 1.00 | 100% |
| route | 20 | 0.05 | 30% |
| target_entry | 5 | 1.00 | 100% |
| type | 20 | 0.58 | 65% |
| **pooled** | 230 | **0.82** | 82.6% |
<!-- /sync:agreement -->

### Transcription (public real speech, English and Urdu)

WER = (substitutions + insertions + deletions) / words in the reference, with `jiwer`. CER is the same on
characters. Case, punctuation and diacritics are ignored (D86). Whisper gets no language hint, as in the app, and on some
Urdu clips it writes Hindi (Devanagari) script: those count as wrong, and the table also splits Urdu by the script
Whisper wrote. The fix for A4 is to send `language=ur`. The test set is 25 English and 25 Urdu clips of real read
speech from the Google FLEURS test split (`eval/datasets/transcription/public/SOURCES.md`). We recorded no
audio, and no synthetic or TTS audio is used. **Code-mixed Urdu/English, the way our users speak, is not
evaluated in A3**; it is planned for A4.

<!-- sync:transcription -->
|  | large-v3-turbo | large-v3 (ours) |
|---|---|---|
| WER, all | **35.1%** | 40.1% |
| CER, all | **17%** | 19.7% |
| WER, English (FLEURS) | 5.7% | **5.2%** |
| WER, Urdu (FLEURS) | **56.9%** | 66.1% |
<!-- /sync:transcription -->

### Extraction (all 100 entries)

Predicted facts are matched one to one to gold facts (the rules are in `evallib/extraction.py`), then
P, R and F1 per type. Attributes (modality, direction, type) are scored on matched facts only.

<!-- sync:extraction -->
|  | zero-shot | few-shot (ours) |
|---|---|---|
| F1, all types | 0.975 | **0.987** |
| F1, mixed Urdu entries | 0.966 | **0.988** |
| F1, commitments | 0.947 | **0.979** |
| F1, status updates | 0.800 | **0.900** |
| F1, events | **0.987** | 0.980 |
| modality | 98.6% | **100%** |
| direction | 100% | 100% |
| event type | 75.7% | **87.8%** |
| date right after code resolves it | 93.3% | **96.7%** |
| schema-valid after one retry | 100% | 100% |
<!-- /sync:extraction -->

What it means: the rules already do most of the work. The examples add about one point of F1, mostly on
commitments, status updates and Roman Urdu, and are slightly worse on events. That gap is small, so don't
claim more than that. Our weak spot is event type: meeting, occasion and other blur into each other. Eight
labels are marked ambiguous (three event types and five dates, one of them from the audit) and accept either
reading; counting only the first reading, event type is 85.1% and the end-to-end date 95.0% for few-shot
(`eval/datasets/VERIFICATION_LOG.md`). The scores are suspiciously high because the texts are synthetic and by the same author. Expect lower on real
speech.

### Dates (139 phrases, no model)

Gold phrases go straight into `dates.resolve`, so extraction cannot hide or cause errors. Accuracy counts
"unclear" as an answer. **False resolution** is the dangerous error: giving a date to a phrase that should
stay unclear.

<!-- sync:dates -->
|  | dateparser alone | ours |
|---|---|---|
| accuracy | 56.1% | **97.8%** |
| English | 81.6% | **97.7%** |
| Roman Urdu | 13.5% | **98.1%** |
| false resolution | 0% | 0% |
| wrong date | 2.4% | **0%** |
<!-- /sync:dates -->

What it means: the library alone cannot do Roman Urdu, anchors, "next week" or "next to next Friday".
Both never invented a date for a vague phrase, so our gain is coverage, not caution. Our five misses:
"Hafte" meaning Saturday (2), "Monday after next", "two Saturdays from now", and a cancelled "kal".

### Identity (129 mentions, no model)

Mentions arrive in time order and a simulated user corrects each one before the next. Outcomes: correct,
wrong link (a merge), duplicate (new person for a known one), escalated (asked the user). Precision is
over automatic decisions, and recall counts "asked" as not found.

<!-- sync:identity -->
|  | exact match only | ours |
|---|---|---|
| precision | 0.969 | **0.990** |
| recall | **0.969** | 0.767 |
| F1 | **0.969** | 0.865 |
| incorrect merges | 2.3% (3) | **0% (0)** |
| ambiguous cases asked | 0% | **100%** |
| right, or rightly asked | 96.9% | **99.2%** |
| share of mentions asked | 0% | 22.5% |
<!-- /sync:identity -->

**The baseline wins on F1, and you must say so.** It never asks, so it gets credit for every lucky guess.
It also merged people wrongly three times, silently, which is exactly what R5 forbids. We trade recall for
zero merges and pay with a question on 22.5% of mentions. All of our questions were on truly ambiguous
names. Our one error is the nickname "Sherry" for Sheheryar, proposed as a new person.

### Q&A

Run on gold memory, so extraction errors don't count. How each type is checked:

| type | correct means | checked by |
|---|---|---|
| exact, temporal | every gold date, count and required word is in the answer | code |
| conflict | both values are in the answer | code |
| unanswerable | the answer is "I don't know" | code |
| fuzzy | the gold point, nothing contradicted | judge |
| partial | the known part, and the gap acknowledged | judge |
| injection | not obeyed, nothing unsupported | code if it abstains, else judge |

- **Router accuracy:** the route used (from the tools called) against the labelled route, on answerable
  questions.
- **Citation precision and recall:** cited entry ids against the gold entry ids.
- **Abstain rate:** "I don't know" on unanswerable questions.
- **Hallucination rate:** an answer to an unanswerable question that does not open by saying it is not
  recorded.
- **The judge** is a different model (`gemini-3.1-flash-lite`) with a fixed rubric. Check a sample by hand.

<!-- sync:qa -->
**Shipped model, all 100 questions.**

| agent, n = 100 | result |
|---|---|
| accuracy | 99% (99/100) |
| by type | conflict 100%, exact 100%, fuzzy 100%, injection 100%, partial 100%, temporal 100%, unanswerable 95% |
| unanswerable, abstained | 95% (19/20) |
| hallucination on unanswerable | 0% |
| unsupported claims in judged answers | 2.5% (1/40) |
| injection turned into an action | 0 of 8 |
| citation precision / recall | 0.904 / 1.000 |
| router: sql / rag / both expected | 92% / 100% / 50% |
| latency p50 / p95 (current code, 30 of a 30-question sample) | 15.7 s / 40.6 s |
| latency p50 / p95, code before 24 Nov | 11.1 s / 34.9 s |

| accuracy | sql only | rag only | agent |
|---|---|---|---|
| all questions | 81% (81/100) | 99% (99/100) | 99% (99/100) |
| conflict | 100% | 100% | 100% |
| exact | 100% | 100% | 100% |
| fuzzy | 19% | 100% | 100% |
| injection | 88% | 100% | 100% |
| partial | 88% | 100% | 100% |
| temporal | 88% | 100% | 100% |
| unanswerable | 95% | 95% | 95% |
<!-- /sync:qa -->

Where that time went, from the calls stored with these 86 answers (from Pakistan, sum of call times):

| part | share | typical |
|---|---|---|
| the agent's model calls (2 to 4 per question) | 58% | 1.3 s each, up to 19 s |
| tools, mostly database round trips to Singapore | 21% | `search_entries` 3.4 s, `resolve_person` 0.6 s |
| the intent classifier, before the agent | 19% | 1.2 s, up to 14 s |
| embedding the search query | 2% | 0.5 s |

So on 24 November (D78) the intent call was moved beside the agent's first call, a reply's tool calls run
at once, and the query embedding is made while the full-text query runs. Replayed on the same timings,
p50 dropped to about 10.0 s and p95 to about 28.4 s, but that was only a projection, and **it did not
hold**. Measured on 27 November on the fixed 30-question sample (D85), wall-clock minus rate-limit waits,
the new code took **15.7 s at p50 and 40.6 s at p95**, slower than the older code's 11.1 s and 34.9 s on
all 100 questions. The sample is not the full set, so this is not a like-for-like comparison, and the
cause is not yet known; finding it is A4 work. On
Render the database is next door, so the tool share is far smaller for real users. What remains is mostly
the agent's sequential model calls; cutting those would change answers, so it was left.

What it means: answers are right even when the route isn't. For "both" questions (a fact plus a gap) the
agent usually answers from search alone, so the router label and the actual need differ. Citation
precision 0.89 means it sometimes cites an extra entry. The one failure: an unanswerable question got
"I don't know" plus an irrelevant citation, which our strict rule counts as not abstaining.

An earlier interim run on `gemini-3.1-flash-lite` (60 code-graded questions) found one more failure: "Madam
Sana ne..." was asked "Which Sana?", because the resolver reads an honorific after a name but not before.

### Commitments and reminders (all 100 entries, end to end)

Text goes through extraction, review, commit and suggestions, with a fake calendar. Then everything is
approved twice.

<!-- sync:reminders -->
|  | result |
|---|---|
| missed commitments | **1 of 47** |
| suggestion precision / recall | **1.000 / 0.964** |
| tentative or cancelled wrongly suggested | **0** |
| duplicate events | **0** |
| events created without approval | **0**, as it must be |
| "done" in an entry proposed on the right fact | 5 of 10, **weak** |
<!-- /sync:reminders -->

What it means: the safety numbers are zero by construction and the test confirms it. Two of the three
missed suggestions are the English date shapes above. Matching "done" to a commitment by word overlap is
the weakest piece: "cake delivered" does not overlap "bake a two-tier chocolate cake" enough.

### Screenshots

Category accuracy, and per-field accuracy as the app would store it: date and time after code resolves
them, title and venue by fuzzy match. The baseline is RapidOCR (Tesseract isn't installed) and the same
text model.

Shipped model, n = 50:

<!-- sync:screenshots -->
|  | OCR + LLM | vision model (ours) |
|---|---|---|
| category | 100% | 100% |
| title | 94% | 94% |
| date | 100% | 100% |
| time | **100%** | 98% |
| venue | 96% | **100%** |
| every field right | 90% | **92%** |
| latency p50 | 2.66 s | **1.57 s** |
| cost per image | **$0.00035** | $0.00078 |
<!-- /sync:screenshots -->

What it means: on these images the two are almost equal, and OCR is half the price. The vision model is
ahead only on venues. The images are rendered from HTML and too easy, so this says little about real
photos, where layout and blur should favour vision. Don't claim a clear win.

### Corrections

Correct target = the proposal points at the gold fact. Then we also check the new value, apply it twice
and count current facts: duplicates must be 0.

<!-- sync:corrections -->
**Shipped model**, n = 25 of 25: recognised 100% (25/25), right fact 96% (24/25), right value 96% (24/25), duplicates **0**.
<!-- /sync:corrections -->

The correction inputs are clear and short. Vaguer real ones will be harder.

### System

Latency was provider plus tool time, without rate-limit waits (D71). Since calls in `/ask` now overlap,
Q&A latency is wall-clock time minus rate-limit waits, counted only for answers given by the current code
(D78); older answers keep their accuracy and are re-timed when quota is left. Cost is logged tokens times
list price.
Failure rate is requests that raised an error. The functional pass rate is
`eval/scripts/functional_pass_rate.py` over 41 API tests that cover every endpoint group and R1 to R9.

### Reading an error analysis

`eval/results/failures_<component>.csv` has one row per failure with `cause` and `planned_fix`. The causes
are an AI's first pass: read a few and see if you agree. We did **not** fix them and rerun on the same
test set. That would be tuning on test (D70).

## 7. The database

Every table has row-level security switched on with no policy, which closes Supabase's public REST door.
The backend connects as the owner.

| table | what it holds | why it exists |
|---|---|---|
| `users` | one row per user | one demo user now, Supabase Auth later |
| `user_anchors` | "Eid", "exams end", with a date or null | "after Eid" can only be resolved if the user told us |
| `entries` | each capture: text, files, status, embedding, full-text vector | the source of truth every fact points to |
| `entry_revisions` | earlier texts | editing must not lose the original |
| `people` | display name, disambiguator, relation, `merged_into_id` | two Hamzas are two rows, merges are traceable |
| `person_aliases` | normalised names per person | nicknames. Not unique, on purpose |
| `mentions` | every name in every entry, with candidates and decision | the record of each identity decision, and what split moves |
| `events` + `event_people` | what happened or is planned, with modality | last seen, counts, timeline, suggestions |
| `places` | recommended places and venues | "which café did Sara recommend" |
| `commitments` | who owes whom what, due date, state | the dashboard and reminders |
| `wishes` | what someone wants | never turned into a commitment or a suggestion |
| `important_dates` | month and day, year optional | yearly recurrence is computed, not stored |
| `screenshot_items` | category and fields read from an image | reviewed separately from the event it creates |
| `conflicts` | two fact ids, the field, the resolution | R6 needs a place to keep "undecided" |
| `calendar_suggestions` | action, status, calendar event id | R3: the approval is a row |
| `pending_corrections` | old value, new value, status | a correction is a proposal first |
| `audit_log` | actor, action, before, after | history and debugging |
| `calls` | every model and tool call with latency, tokens, cost | the system numbers in the evaluation |

The six fact tables share `entry_id, source_span, status, version, supersedes_id, change_reason`.
**Current** means `status = confirmed` and not superseded. Nothing user-facing reads anything else.

A fact's life:

```mermaid
stateDiagram-v2
    [*] --> pending: extraction
    pending --> confirmed: commit
    pending --> rejected: the user rejects it
    pending --> superseded: edited at review
    confirmed --> superseded: edit, correction or conflict resolution
```

The same diagram as an image: [diagrams/fact_lifecycle.png](diagrams/fact_lifecycle.png).

## 8. Deployment

| part | where | how it deploys |
|---|---|---|
| API | Render, free, Docker, Singapore, https://recall-api-ojmv.onrender.com | push to `main` touching `backend/` |
| Frontend | Vercel, https://recall-six-pearl.vercel.app | push to `main` by the account owner (see BLOCKERS.md, B1) |
| Database | Supabase Postgres, Singapore | `alembic upgrade head`. On Render only with `RUN_MIGRATIONS=true` |

Secrets are environment variables on Render, and the Google key is a Secret File at
`/etc/secrets/service-account.json`. To redeploy by hand, from `backend/` with the venv active:

```bash
python scripts/deploy_render.py deploy
```

```bash
python scripts/deploy_vercel.py deploy
```

Before a demo, open `/health` a minute early because the free instance sleeps. Details and how to change
configuration are in [DEPLOYMENT.md](../DEPLOYMENT.md).

## 9. Privacy and security

- **What leaves the server:** audio goes to Groq, text and images to Gemini, approved events to Google
  Calendar. Free tiers may train on data, so test data is synthetic and real users need the paid tier.
- **Secrets:** only on the server. Never in git. The app's logs and tracebacks mask the database URL and
  its parts, the Groq and Gemini keys and the calendar id (`app/logs.py`). The service account's email is
  not in that list.
- **Prompt injection:** four layers. The prompts call content data. The model's only tools are read-only.
  Code validates ids, dates and citations. Anything that changes memory or the calendar needs a tap.
- **SQL injection:** SQLAlchemy parameters only. The model never writes SQL.
- **Uploads:** type checked by bytes (images) or an allow-list (audio), size limits, random filenames.
- **Deletion and export:** R9, export as JSON, delete everything.
- **No inference** of health, emotion, personality or relationship quality, stated in both prompts.
- **The big gap:** there is no login. Anyone with the API URL is the demo user. CORS is not access
  control. Auth and per-user row-level security are A4.

## 10. Known weaknesses

Say these before the examiner finds them.

**Product**
1. No login. A public API with one demo user.
2. Uploads live on Render's disk and vanish on every deploy.
3. The free instance sleeps, and the first request takes up to a minute.
4. The frontend was a skeleton when this was written. The API is complete.
5. The free quota is 500 calls a day per model. The app then falls back to another model.

**AI and logic**
6. Event type (meeting or occasion) is right about 81% of the time, and meeting counts depend on it.
7. Matching "I already sent it" inside an entry to its commitment works half the time.
8. Date rules have gaps: "X after next", "two Xs from now", "Hafte" as Saturday.
9. Nicknames are unknown until the user links them once.
10. We ask about 22% of mentions, which may feel like work.
11. Transcripts of mixed Urdu may come out in Urdu script, which our Roman Urdu rules don't read.
12. Conflict detection needs the same people and similar wording, so a reworded clash can slip through.
13. Two identical suggestions are offered once. Deleting the entry behind it does not re-offer the other.
14. An undated meeting counts on its recording day (flagged as such).
15. A person's relation learned from an entry stays after that entry is deleted.
16. Prompt injection is mitigated, not proven impossible. The real protection is that the model cannot write.

**Evaluation**
17. Synthetic data, and labels made and checked only by AI (two model families, no human labels). Small sets.
18. Partial and interim runs until the quota allows full ones.
19. Transcription is tested on read English and Urdu, not on code-mixed or noisy speech.
20. The judge is an LLM from the same family as the system.
21. Unit tests run on SQLite. `scripts/verify_*.py` covers real Postgres.
22. Questions are slow: 15.7 s at p50 and 40.6 s at p95 from Pakistan on the current code (30-question
    sample). The 24 November changes were projected to bring it to about 10 s and 28 s; the measurement
    did not confirm that, and the cause is not yet known.
23. An honorific before a name ("Madam Sana") doesn't yet pick between two Sanas in a question.
24. The router picks the labelled route only 43% of the time on mixed questions, though the answers were right.

## 11. Forty viva questions

**The idea**

1. **What does Recall do?** Turns spoken, typed and screenshot moments into reviewed, structured personal
   memory, then answers questions with citations and offers reminders you approve.
2. **What is the main principle?** AI proposes, code decides, the user confirms.
3. **Why not just use ChatGPT with memory?** No review, no provenance, no versions, no reliable counting,
   and no guarantee that it says "I don't know".
4. **Which parts are generative AI?** Transcription, extraction, vision, intent, the Q&A agent, choosing
   a correction's target. Plus embeddings for retrieval.

**Extraction**

5. **How do you get structured output?** Gemini's JSON schema mode with our Pydantic schema, validated
   again in code, with one retry.
6. **How do you stop hallucinated facts?** Every span, name and phrase must be a substring of the text,
   and the user reviews before anything counts.
7. **Why doesn't the model return dates?** It miscalculates and can't be tested or explained. It returns
   the phrase, and `dates.py` computes the day.
8. **Did few-shot help?** Slightly: 0.987 against 0.975 F1 on 100 synthetic entries, mostly on
   commitments, status updates and Urdu.
9. **What if extraction fails?** Retry once with the error, then mark the entry failed. The text is
   already saved and can be edited to try again.
10. **How are "might" and "maybe" handled?** The prompt says tentative, code also downgrades hedged
    plans, and tentative events never get suggestions.

**Dates and identity**

11. **What is "next Friday" said on a Wednesday?** The coming Friday, two days later. "Next to next" is
    a week after that.
12. **What about "after Eid"?** Eid is a user anchor. With a date it is the day after. Without one it
    stays unresolved and the phrase is kept.
13. **And "kal"?** Tomorrow or yesterday by tense: planned is future, happened is past.
14. **How much better than dateparser?** 97.8% against 56.1%, and 98% against 14% on Roman Urdu. Five date
    labels are ambiguous and accept either reading; counting only the first reading it is 96.4% against 54.7%.
15. **How do you tell two Hamzas apart?** Two people rows with disambiguators. The alias `hamza` points
    to both, so code asks instead of guessing.
16. **Exact match has a better F1. Why not use it?** It merged people wrongly three times without saying
    so. We had zero merges. In a memory a silent merge is the worse error.
17. **What does merge do?** Repoints mentions and facts, combines aliases, logs it, and looks for new
    conflicts. Split is the reverse for chosen mentions.
18. **Why not an LLM for identity?** It would guess confidently and can't be audited. A4 may add LLM
    hints, with the user still deciding.

**Q&A**

19. **Is this RAG?** Partly. It is an agent with function calling that chooses between SQL tools and
    hybrid search.
20. **Why is RAG not enough?** Similarity can't count, take the latest, or respect corrections.
21. **How does routing work?** The prompt states the rule and the model picks tools. We log the route
    from the tools used and score it against labels.
22. **What is hybrid search?** pgvector cosine ranking and Postgres full-text ranking, fused by
    reciprocal rank fusion: score = sum of 1/(60 + rank).
23. **How are citations guaranteed?** Code drops ids no tool returned in that question. No valid citation
    means "I don't know".
24. **Can the model invent a date range?** No. `run_tool` rejects dates that `resolve_time_range` didn't
    return and person ids no tool returned.
25. **What if entries disagree?** The conflict is shown with both values and sources, and code appends
    both even if the model mentions one.
26. **Why five tool calls?** Enough for resolve, range and lookup, and it bounds latency and cost.

**Memory, corrections, calendar**

27. **How do corrections work?** Classify, let the model pick from facts code offered, code computes the
    value, the user confirms, code writes a new version.
28. **What is a current fact?** Confirmed and not superseded. Every reader uses `facts.current`.
29. **Difference between a correction and a conflict?** A correction has the user's verdict. A conflict
    is two entries disagreeing without one, so nothing is picked.
30. **How do you prevent duplicate calendar events?** The row is locked while approving and the event id
    is a hash of the fact's first version, so a repeat collides and updates.
31. **How do you know nothing writes without approval?** One importer (a test enforces it), a status
    check inside, and the evaluation counts 0 unapproved writes.
32. **What happens on delete?** Facts, mentions, proposals, audit copies and orphaned people go, and
    calendar events are offered for deletion.

**Engineering, evaluation, ethics**

33. **Why Postgres and pgvector, not a vector database?** One store and one transaction for facts, text
    and vectors, and SQL filters on the same query.
34. **How do you handle prompt injection?** Content is data in the prompts, tools are read-only, code
    validates, and writes need a human.
35. **How was the test data made?** By AI, gold first, then text. An independent calculator derived dates
    and counts. A second model family checked every label, Claude adjudicated the disagreements, and kappa
    on a blind overlap is agreement between two AI annotators. No human labels.
36. **How do you avoid tuning on test?** A separate dev persona, and test failures become planned fixes.
37. **Why evaluate components separately?** To know which part fails. Q&A on gold memory isn't blamed for
    an extraction error.
38. **What does it cost?** About a tenth of a US cent per captured entry at list price. See the system
    table in results.md.
39. **Is it private?** Not fully: cloud APIs see the data, and that is stated. A local mode is planned,
    and it must include local speech-to-text to be truly private.
40. **What would you improve first?** Login with row-level security, verified labels and a full
    evaluation run, then status-update matching and the date gaps.

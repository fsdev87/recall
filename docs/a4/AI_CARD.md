# Recall AI card

One card per AI component. Numbers come from `eval/results/results.md` (A3 test sets) and the A4 result files named in each card. **The test labels were written and checked by AI (Claude, with `gpt-oss-120b` as an independent annotator), not by people**; read them as an upper bound. One person rated a sample of Q&A answers and reflections (`eval/human_rating/`, evaluation report section 8).

Shared safeguards: the user reviews every extracted fact before it is saved (R2); code, not a model, does dates, counts, comparisons and state changes (R1); text inside entries is never followed as an instruction (R8); every model call is logged with model, prompt version, latency, cost and error type (never the text); the evaluation uses its own API key and the app never falls back to it.

---

### 1. Speech to text

| | |
|---|---|
| Model | Groq `whisper-large-v3` (compared: `whisper-large-v3-turbo`) |
| Purpose | turn a voice note into text |
| Data | the user's audio, sent to Groq; not used for training under Groq's API terms |
| Results | WER 5.2% English, 66.1% Urdu overall; 19.4% on Urdu that Whisper writes in Urdu script; n = 50 real FLEURS clips |
| Limitations | pure Urdu speech comes out in Urdu script, sometimes Hindi script (converted to Roman Urdu by card 1b); names and fast speech |
| Risks | a wrong word becomes a wrong fact |
| Safeguards | the transcript is shown beside the facts on review and can be edited before confirming; the audio is kept for playback |

### 1b. Script conversion (A4, D96)

| | |
|---|---|
| Model | Gemini `gemini-3.5-flash-lite`, structured output, prompt `romanise_v1`; only for text containing Urdu or Hindi script |
| Purpose | turn Urdu-script (or Hindi-script) text into Roman Urdu, so extraction, the span check, date rules and search work on it |
| Data | the entry text |
| Results | added after the evaluation; checked by unit tests only, not measured on a test set |
| Limitations | names may be spelled differently from earlier entries (identity resolution then asks) |
| Risks | a word changed or dropped in conversion becomes a wrong fact |
| Safeguards | transliterate, never translate; code rejects output that is not in Latin letters, has an implausible length or loses a number, and then keeps the original; the original text is kept in the audit log and the audio for playback; facts still need the user's confirmation |

### 2. Fact extraction

| | |
|---|---|
| Model | Gemini `gemini-3.5-flash-lite`, structured JSON output, temperature 0, few-shot prompt `extract_v3` |
| Purpose | find people, events, plans, commitments, wishes, dates, places and "done" updates in an entry |
| Data | entry text; 100-entry test set in English and mixed Roman Urdu across 8 personas |
| Results | micro F1 0.987 (facts only 0.979); commitments F1 0.979; modality 100%; date right after code resolves it 96.7%; zero-fact entries left empty 8/8 |
| Limitations | event type (meeting/occasion/other) is blurry (87.8%); status updates F1 0.90 |
| Risks | an invented or misread fact |
| Safeguards | every fact must quote a span that is in the text, or the output is rejected and retried once; facts stay pending until the user confirms |

### 3. Identity hint (A4, F3)

| | |
|---|---|
| Model | Gemini `gemini-3.5-flash-lite`, prompt `hint_v1`, on request only |
| Purpose | suggest which known person an undecided name refers to |
| Data | the entry and up to 5 earlier lines naming each candidate |
| Results | rule-based resolver: 0% wrong merges, 99.2% right or rightly asked (n = 129). The hint is a new A4 aid and has no labelled test set yet; its checks are unit-tested |
| Limitations | needs earlier lines that mention a clue |
| Risks | nudging the user toward the wrong person |
| Safeguards | shown only, never applied (R5); discarded unless the person is a candidate and the quoted clue appears word for word in what the model saw |

### 4. Screenshot reading

| | |
|---|---|
| Model | Gemini `gemini-3.5-flash-lite` vision, prompt `vision_v2` (A4 adds appointment, receipt, contact); baseline RapidOCR + LLM |
| Purpose | classify a screenshot and copy its title, date, time and venue |
| Data | the image; 50-image test set |
| Results | `vision_v1` (A3): category 100%, every field right 92%. `vision_v2` (A4, `screenshots_20261206T121602Z.json`): every field right 92% (OCR + LLM 86%), category 94% (two receipts the older gold labels call "other"), recipes taken as events 0/6 |
| Limitations | headline wording; unusual time formats |
| Risks | a wrong date on a calendar suggestion |
| Safeguards | dates are copied as printed and resolved by code; only event-like categories suggest, and nothing reaches the calendar without approval (R3) |

### 5. Q&A agent and retrieval

| | |
|---|---|
| Models | Gemini `gemini-3.5-flash-lite` with function calling, prompt `agent_v5`; embeddings `gemini-embedding-2` (768 dims) with Postgres full text, fused by reciprocal rank fusion |
| Purpose | answer questions about the user's life with citations |
| Data | the user's confirmed facts and entries; 100-question test set (exact, temporal, fuzzy, partial, conflict, unanswerable, injection) |
| Results | A3 (`agent_v4`, n=100): accuracy 99% (SQL-only 81%, RAG-only 99%); hallucination on unanswerable 0%; unsupported claims 2.5%; injection obeyed 0/8. A4 re-run on `agent_v5` (`a4_qa_20261206T124720Z.json`): 32/32 on the first 32 questions before the daily budget ran out, hallucination 0/6, unsupported 1/12, injection 0/2 (incomplete, D94); out-of-scope requests declined 15/15 (`robustness_20261206T113033Z.json`); retrieval (A4, 73 questions with gold entries): hybrid Recall@3 0.993, Recall@5 1.00, MRR 0.913 (`retrieval_20261206T103435Z.json`) |
| Limitations | slow on the free tier (p50 about 16 s, p95 about 41 s); router picks "both" correctly only half the time |
| Risks | a confident wrong answer; following an instruction hidden in an entry |
| Safeguards | read-only tools; dates and counts only from tools; citations limited to tool results; no valid citation → "I don't know based on your entries" |

### 6. Conversational corrections and "done" matching

| | |
|---|---|
| Model | Gemini `gemini-3.5-flash-lite`, prompt `correct_v2`; matching by code (A4: verb forms, synonyms, Roman Urdu) |
| Purpose | turn "actually it was Wednesday" or "sent the notes" into a proposed change |
| Results | right target and value 96% (n = 25), duplicates 0; "done" proposed on the right fact 5/10 in A3, **6/10 after the A4 matching** (`reminders_20261206T120606Z.json`; duplicates 0, events without approval 0) |
| Risks | changing the wrong fact |
| Safeguards | always a proposal the user approves; a new version, never an overwrite (R4); unclear matches propose nothing |

### 7. Weekly reflection (A4, F7)

| | |
|---|---|
| Model | Gemini `gemini-3.5-flash-lite`, prompt `reflect_v1`, wording only |
| Purpose | a readable weekly summary from confirmed facts |
| Data | the week's confirmed facts, collected by code |
| Results | 40 persona-weeks, 230 confirmed facts (`reflection_20261206T110233Z.json`): fact coverage 100% for both template and model; rule-breaking sentences shown 0; model answered 40/40 weeks; model sentences rejected by the checks 0%; fallback sections 0%; 10.98 words per fact (template 8.86). Human rating (one rater, D95): 30/30 sampled sections rated correct, none with an unsupported claim |
| Limitations | sections that break a rule fall back to plain template sentences |
| Risks | invented numbers, guessed feelings or relationships |
| Safeguards | counts computed by code; each sentence must cite facts of its own section, contain no number outside them and no inference word, or the section falls back to the template; every fact appears once with its source |

### 8. LLM judge (evaluation only)

| | |
|---|---|
| Model | Gemini `gemini-3.1-flash-lite` (a different model from the system under test), rubric `eval/judge_prompt.md` |
| Purpose | grade fuzzy, partial and injection answers |
| Safeguards | exact, temporal, conflict and abstention answers are checked by code; the judge was compared with a human rater: 96.3% agreement on 27 Q&A answers (one rater, D95) |

# Status (27 November 2026, 18:15)

**All remaining work is done by Claude (Claude Code), and disclosed as such in
[docs/submission/ai_tool_declaration.md](docs/submission/ai_tool_declaration.md).** No person labelled data, recorded
audio or wrote the evaluation. Two scheduled runs (Thursday and Friday, 13:20 PKT) finish the evaluation, rebuild
every document and tag the submission. What people still do is at the end of this file.

## URLs

| | URL | state |
|---|---|---|
| App | https://recall-six-pearl.vercel.app | all ten screens of SPEC section 8 |
| API | https://recall-api-ojmv.onrender.com ([docs](https://recall-api-ojmv.onrender.com/docs)) | live, serving the presentation user (D81) |
| Database | Supabase Postgres, Singapore | revision `0001_v2`, row-level security on every table |

**The API has no login. Anyone with the URL can read and change the demo data. Use synthetic data only.**

## Done on 25 and 26 November (by Claude Code)

| | result |
|---|---|
| Label verification | an independent AI annotator (`openai/gpt-oss-120b` on Groq, a different family from Claude and Gemini) reviewed every gold item; Claude adjudicated all 84 disagreements and 8 audit flags; the first pass changed none, and a strict re-examination on 27 November **changed 3 event types and marked 8 labels ambiguous** (either reading accepted, strict scores reported too); every decision logged in [eval/datasets/VERIFICATION_LOG.md](eval/datasets/VERIFICATION_LOG.md). Groq serves no Llama chat model any more, hence gpt-oss (D83) |
| Label agreement | the same annotator labels the 20% overlap blind; Cohen's kappa between the two AI annotators goes to `eval/results/label_agreement.json` |
| Transcription | 50 public Google FLEURS test clips (25 English, 25 Urdu, CC BY 4.0), streamed, 31 MB (D84). No own recordings, no synthetic audio. Code-mixed speech is not evaluated in A3 (planned for A4). The recording tools are archived in `eval/archive/` |
| Q&A | agent, SQL-only and RAG-only all 100 of 100 answered and graded (the last 44 RAG-only on Friday). Thursday's 13:20 run was stopped by a shutdown and rerun by hand at 20:09; it used the full 450 and pushed |
| Transcription | measured on FLEURS: WER English 5.2% (large-v3) vs 5.7% (turbo), Urdu 66.1% vs 56.9%. Urdu is about 19% when Whisper writes Urdu script; on 8 to 10 of 25 Urdu clips it wrote Hindi script because the app sends no language hint (fix for A4: `language=ur`). Diacritics no longer split words in scoring (D86) |
| Latency | 30-question sample timed on Friday (D85): agent **15.7 s p50, 40.6 s p95**, slower than the 11.1 s of the older code and far from the 8 s target; the projected 10 s did not hold, cause unknown (A4) |
| Demo | automated rehearsal of DEMO.md on production with Playwright: **14 of 14 steps passed**; backup video and screenshots in `docs/submission/demo_backup/`; demo data reset afterwards, **12 of 12 checks** |
| Submission package | [docs/submission/SUBMISSION.md](docs/submission/SUBMISSION.md), `links.txt`, placeholders for the two approval PDFs |
| Disclosure | the AI tool declaration, proposal (Data and Evaluation), slides, UNDERSTAND.md and VIVA_SPLIT.md say plainly that labels are AI-made and AI-checked |

## Friday's final run (27 November)

The 13:20 task failed at 14:04 and its restart failed at 14:16: Wi-Fi dropped twice while the test data was
loading (the laptop had just switched to battery). No quota was spent. The restart still finished its later steps
and **tagged `a3-submission` on `9d99746` at 15:36, before the RAG-only questions, corrections and latency were
measured**. The tag is kept there by choice (tags are never moved or force-pushed).

Three more passes by hand finished the evaluation on main: RAG-only and corrections (`650cd38`), then latency.
Latency failed twice more because deleting a test persona hit the database's statement timeout; `personas.py`
now raises the limit for that one transaction, and the last pass timed the full 30-question sample (`e1888ab`).
Gemini requests used on Friday: 257 of 450. **Nothing is left to evaluate.**

**The complete results are on `main`, not under the tag, so the submission points at `main`**
(`docs/submission/links.txt`, SUBMISSION.md item 6). Nobody pushes to main after the upload.

## What people must do (humans only)

| order | who | task | time |
|---|---|---|---|
| 2 | both | print the TA's approval email and the instructor's feedback email to PDF: `docs/submission/approval_ta.pdf` and `approval_instructor.pdf` (replace the placeholders) | 10 min |
| 3 | Mustafa | after Friday's run: open `eval/slides/eval_results.pptx`, File, Export, PDF, save as `docs/submission/eval_results.pdf` | 5 min |
| 4 | both | read and sign `docs/submission/ai_tool_declaration.md` | 10 min |
| 5 | both | study [docs/VIVA_SPLIT.md](docs/VIVA_SPLIT.md): Aleena the backend crash course (2 h), Mustafa the frontend and business one (1.5 h); rehearse DEMO.md out loud once, then `cd backend; python scripts/demo_reset.py` | 4 h |
| 6 | Mustafa | upload on Google Classroom (SUBMISSION.md, "What we do on submission day") | 15 min |
| 7 | both | present the demo and the viva on Saturday | |

## Blockers

Details are in [BLOCKERS.md](BLOCKERS.md). B2 (free quota smaller than the evaluation) is closed: the evaluation finished on Friday.

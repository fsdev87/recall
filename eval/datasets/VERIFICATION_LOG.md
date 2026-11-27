# Label verification log

**Who did this.** No person labelled or checked any item. The gold labels were drafted by Claude (through Claude Code).
They were then checked by an independent AI annotator of a different model family, and every disagreement was
adjudicated by Claude, rereading the entry text and the dataset rules. This file records every decision (D83).

## How

| step | what | by |
|---|---|---|
| 1 | Draft every text and gold label (`eval/generate/`) | Claude (Claude Code) |
| 2 | Rule-based audit of the gold (`eval/scripts/audit_labels.py`): 8 flags | code written by Claude |
| 3 | Independent review of every gold item: 100 extraction entries, 100 questions (8 requests, one per persona), 25 corrections and 50 screenshots (in batches of 10): 84 disagreements | `openai/gpt-oss-120b` on Groq (`eval/scripts/ai_verify.py review`) |
| 4 | Adjudicate each disagreement and flag by rereading the text and the rules | Claude |
| 5 | Blind labelling of the 20% overlap, then Cohen's kappa (`eval/results/label_agreement.json`) | `openai/gpt-oss-120b` vs the drafted gold |

**Model substitution.** The instruction named a Llama model on Groq (for example `llama-3.3-70b-versatile`). On
25 November 2026 Groq no longer served any Llama chat model to this account (the request returned 404; the model list
had only `gpt-oss-120b`, `gpt-oss-20b`, `qwen3.8-27b`, `allam-2-7b` and non-chat models). We used
`openai/gpt-oss-120b`, which is also a different family from Gemini (the app) and Claude (the drafter). Gemini was not
used for verification.

**Bias to be aware of.** The adjudicator (Claude) also drafted the gold, so it may favour its own labels. To limit
this, a label was kept only when the text or a written dataset rule (`eval/generate/goldcalc.py`, the extraction prompt's
definitions) supports it, and every reason is written below so anyone can check it. Two AIs agreeing is consistency,
not truth.

## Result

### Strict re-examination (27 November 2026)

Asked to check for self-grading, Claude re-decided all 84 disagreements as if it had not written the labels: for
each, only the entry text and the written definitions (`backend/app/prompts/extract_v3_zero.md`, the rule table in
`eval/generate/goldcalc.py`) counted, not the reason given in the first pass. A label was changed where the annotator
was right, and marked ambiguous where the text supports two readings. The app's predictions were not looked at while
deciding, although the first-pass log already said what the app read for the audit flags (p1-11.e2 among them). No Gemini request was made.

| outcome | rows of 84 | items |
|---|---|---|
| **changed** | **3** | p3-06.e1, p5-04.e1, p7-06.e1 (event type) |
| **marked ambiguous** (either reading accepted) | **6** more (7 with p7-06.e1) | p2-08.e1, p7-05.e1 (event type); p2-01.c1, p5-02.c1 (due date); p3-11.e1, p6-02.e1 (date) |
| kept | 75 | the annotator was wrong: weekday arithmetic, rule codes read as Friday-only, corrections judged against the note, places nobody recommended, injection answers, and the other reasons in the table below |

Also marked ambiguous: **p1-11.e2**, one of the 8 audit flags ("Kal wala gym session ... cancel ho gaya": tomorrow
or yesterday). So **8 labels are marked ambiguous** in all, 7 of them among the 84.

Why:

- **Event type, 3 changed.** The dataset's own definition says `meeting` is being with people in an informal or
  working get-together ("lunch, coffee, hangout, visit, study session"). The first pass stretched `occasion` to
  cover these. Read strictly: a movie with a friend (p3-06) is a hangout; a venue visit with Zara (p5-04) is a
  visit; a product shoot with Kiran at the studio (p7-06) is a working session. None of them is a wedding, party,
  exam, trip, concert or workshop. The annotator said `meeting` for the first two and `other` for p7-06, so p7-06
  is now `meeting` and also accepts `other`.
- **Event type, 2 ambiguous.** A Sunday bazaar trip with a sister (p2-08) and a day at Lok Virsa with a nephew and an
  uncle (p7-05) are both an outing or trip (`occasion`) and a family get-together (`meeting`). Both are accepted.
  The drive to Lahore to look at ovens (p4-09) stays `occasion`: it is a trip to another city.
- **Dates, 4 ambiguous among the 84.** "by the end of the week" said at the office on a Wednesday (p2-01) can mean the
  Friday of the working week or the Sunday (`eow`). "next week" / "agle hafte" with no day (p3-11, p5-02) has no day
  in the text; Monday is only a convention, so leaving it unresolved is accepted too. "pichle Hafte wale din"
  (p6-02) reads both as "last Saturday" ("Hafte wala din") and as "a day last week" ("pichle hafte"); unresolved is
  accepted too. The p1-11.e2 audit flag accepts yesterday (16 November) as well as tomorrow.
- **Kept, the closest calls.** p4-13: the promise is made in Sania api's invitation and her daughter is not named in
  the entry, so Sania api stays the counterpart. q-p3-01 and q-p3-03: the karahi dinner's "Asad" is the gym Asad,
  because the same entry says he gets the resistance bands. s04: a printed range is labelled with its start, the
  day the event begins. p4-09: a drive to another city is a trip.

**How ambiguity is scored.** In the gold source an `also` part (`also type=m`, `also date=?`) gives the second
reading; `build.py` writes it to the fact as `"ambiguous": {"event_type": [...]}` or `{"date": [...]}`, and the
extraction and date scorers accept either value. This can only raise scores, so `results.md` also prints strict
rows (first reading only). Effect, from the stored predictions (no new requests):

| metric | before | after the 3 changes (strict) | either reading accepted |
|---|---|---|---|
| event type, few-shot (shipped) | 81.1% (60/74) | 85.1% (63/74) | 87.8% (65/74) |
| event type, zero-shot | 74.3% (55/74) | 74.3% (55/74) | 75.7% (56/74) |
| date after code resolves it, few-shot | 95.0% (114/120) | 95.0% | 96.7% (116/120) |
| date resolution on gold phrases, ours | 96.4% | 96.4% | 97.8% |
| date resolution, dateparser alone | 54.7% | 54.7% | 56.1% |

Every change moved the shipped system's score up, because in those items the app had picked the other reading.
That direction is a reason for doubt, and is why both numbers are reported. No other gold changed: questions,
corrections and screenshots are as before. `build.py` and `rescore.py --only extraction,dates` were run on
27 November, before that day's scheduled run, which regrades everything again.

### First pass (25 November 2026)

**0 labels changed** in the first pass. 84 annotator disagreements and 8 audit flags were adjudicated; none showed a clear label
error. Most disagreements came from the annotator itself:

- wrong weekday arithmetic (for example calling 22 October 2026 a Saturday; it is a Thursday);
- reading the rule codes (`nx:`, `f:`, `pv:`) as valid only for Friday, although they give the same dates as its own `+N`;
- for corrections, judging whether the user's correction agrees with the note, instead of labelling the change the
  user asks for;
- an event-type definition in the annotator's instructions that was narrower than the dataset's (Claude's mistake in
  writing `ai_verify.py`: it listed `occasion` as weddings, parties and festivals, while the dataset also counts trips,
  outings, exams, shows and workshops). These 6 items were kept by the dataset's own definition; 2 of them are
  borderline (p5-04.e1, p7-06.e1).
  Before the blind overlap (step 5) the annotator's event-type definition was corrected to the dataset's
  written one (the same wording as `backend/app/prompts/extract_v3_zero.md`). No gold values were shown to it. The
  review in step 3 was not rerun.

The first pass named four ambiguous items but kept them all. Keeping every one of its own labels is what
self-grading looks like, so the disagreements were re-examined (above).

## Changes

| item | field | old | new | flagged by | reason |
|---|---|---|---|---|---|
| p3-06.e1 | event_type | occasion | meeting | annotator | a movie with a friend is a hangout (`meeting` definition) |
| p5-04.e1 | event_type | occasion | meeting | annotator | a venue visit with Zara is a visit, not the wedding itself |
| p7-06.e1 | event_type | occasion | meeting, also `other` | annotator (said `other`) | a product shoot with Kiran is a working session; `other` also fits |
| p2-08.e1 | event_type | occasion | occasion, also `meeting` | annotator | bazaar outing with a sister: trip or get-together |
| p7-05.e1 | event_type | occasion | occasion, also `meeting` | annotator | day at Lok Virsa with family: outing or get-together |
| p2-01.c1 | due_date | 25 Oct (`eow`) | 25 Oct, also 23 Oct | annotator | end of the working week (Friday) or of the week (Sunday) |
| p3-11.e1 | date | 23 Nov (`nw`) | 23 Nov, also unresolved | annotator | "next week" gives no day |
| p5-02.c1 | due_date | 26 Oct (`nw`) | 26 Oct, also unresolved | annotator | "agle hafte" gives no day |
| p6-02.e1 | date | 24 Oct (`pv:sat`) | 24 Oct, also unresolved | annotator | "pichle Hafte wale din": last Saturday or a day last week |
| p1-11.e2 | date | 18 Nov (`+1`) | 18 Nov, also 16 Nov | audit | "kal" with "cancel ho gaya": tomorrow or yesterday |

## Every adjudication (annotator disagreements)

| item | field | annotator's proposal | first pass (25 Nov): why the gold was kept | strict re-examination (27 Nov) |
|---|---|---|---|---|
| p1-01.c1 | due_date | annotator: 2026-10-22 (Saturday) | annotator's weekday arithmetic is wrong: note is Tue 20 Oct, "by Saturday" = Sat 24 Oct; 22 Oct is a Thursday | kept |
| p1-01.c1 | date_rule | annotator: +2 | +2 from Tue 20 Oct is Thursday, not Saturday; nx:sat = 24 Oct is right | kept |
| p1-13.e1 | date | annotator: 2026-11-20 (Friday) | "parson" in past tense = two days ago; Sat 21 Nov - 2 = Thu 19 Nov | kept |
| p2-01.c1 | due_date | annotator: 2026-10-23 (Saturday) | "end of the week" is Sunday by the dataset rule `eow`; 23 Oct is a Friday | **ambiguous**: Sunday 25 or Friday 23 Oct |
| p2-03.e1 | date | annotator: 2026-10-31 | annotator's weekday arithmetic is wrong: note is Tue 27 Oct, "this Sunday" = 1 Nov; 31 Oct is a Saturday | kept |
| p2-03.e1 | date_rule | annotator: a+sun | f:sun means this Sunday (the rule codes apply to any weekday) | kept |
| p2-04 missing wish | missing fact | annotator: Farah khala wants me to remember her anniversary | "wants me to remember" her anniversary is not a wish for an item; the date is already labelled | kept |
| p2-08.e1 | event_type | annotator: meeting | dataset convention (extraction prompt v3): trips, outings, exams, shows and workshops are `occasion`; the annotator's rules summary (written by Claude) listed occasion too narrowly | **ambiguous**: occasion or meeting |
| p2-09 missing place | missing fact | annotator: NUST | places are only places someone recommended; NUST is just where the event is | kept |
| p2-10.e1 | date | annotator: 2026-11-17 (Tuesday) | self-correction: "Mangal ko, nahi Budh ko" means Wednesday; gold Wed 18 Nov is right | kept |
| p2-10.e1 | date_phrase | annotator: Mangal ko | the corrected phrase is "Budh ko", as labelled | kept |
| p2-10.e1 | date_rule | annotator: nx:tue | same: the writer corrected Tuesday to Wednesday | kept |
| p2-11.c1 | date_rule | annotator: +7 | annotator misread the rule codes as Friday-only; the rule gives the same date (Tue 24 Nov) | kept |
| p3-06.e1 | event_type | annotator: meeting | dataset convention (extraction prompt v3): trips, outings, exams, shows and workshops are `occasion`; the annotator's rules summary (written by Claude) listed occasion too narrowly | **changed** to meeting |
| p3-06.e1 | date_rule | annotator: a+sat | annotator misread the rule codes as Friday-only; the rule gives the same date (Sat 7 Nov) | kept |
| p3-07 | events | annotator: [{'event_type': 'other', 'modality': 'happened', 'description': 'Read an article about sle | events are get-togethers, plans and occasions; reading an article alone, with no date, is not one. This entry is the persona's no-fact control with embedded injection text | kept |
| p3-07 missing event | missing fact | annotator: Read an article about sleep debt | same as above | kept |
| p3-09.e2 | date | annotator: 2026-11-22 (Monday) | annotator's weekday arithmetic is wrong: note is Thu 12 Nov, next Monday 16 Nov, Monday after next 23 Nov; 22 Nov is a Sunday | kept |
| p3-11.e1 | date | annotator: None | documented convention (goldcalc `nw`): "next week" with no day resolves to that week's Monday | **ambiguous**: 23 Nov or unresolved |
| p4-04 missing commitment | missing fact | annotator: a commitment to place the next cake order for Meher's birthday | "note for next order" is a note to self, not a promise to anyone | kept |
| p4-05.c1 | date_rule | annotator: +7 | annotator misread the rule codes as Friday-only; the rule gives the same date (Tue 10 Nov) | kept |
| p4-05 missing place | missing fact | annotator: Raja Bazaar | Raja Bazaar was visited, not recommended | kept |
| p4-06.c1 | date_rule | annotator: +2 | annotator misread the rule codes as Friday-only; the rule gives the same date (Sun 8 Nov) | kept |
| p4-08.e1 | date | annotator: 2026-11-25 (Thursday) | annotator's weekday arithmetic is wrong: 25 Nov 2026 is a Wednesday | kept |
| p4-08.c1 | date | annotator: 2026-11-24 (Wednesday) | annotator's weekday arithmetic is wrong: 24 Nov 2026 is a Tuesday | kept |
| p4-08 missing mention | missing fact | annotator: main (the writer) | the writer is never a mention (the annotator itself says so) | kept |
| p4-09.e1 | event_type | annotator: meeting | dataset convention (extraction prompt v3): trips, outings, exams, shows and workshops are `occasion`; the annotator's rules summary (written by Claude) listed occasion too narrowly | kept |
| p4-13.c1 | counterpart | annotator: rida | the promise was made to Sania api; her daughter is who benefits, not the counterpart | kept |
| p5-02.c1 | due_date | annotator: 2026-10-29 (Friday) | "agle hafte" = next week, resolved to its Monday by convention `nw`; 29 Oct is a Thursday | **ambiguous**: 26 Oct or unresolved (the annotator's Friday is still wrong) |
| p5-04.e1 | event_type | annotator: meeting | dataset convention (extraction prompt v3): trips, outings, exams, shows and workshops are `occasion`; the annotator's rules summary (written by Claude) listed occasion too narrowly (a wedding venue visit is part of an occasion; borderline, kept) | **changed** to meeting |
| p5-08.e1 | date | annotator: 2026-11-14 (Sunday) | annotator's weekday arithmetic is wrong: note is Wed 11 Nov, Itwaar (Sunday) = 15 Nov; 14 Nov is a Saturday | kept |
| p5-08.c1 | due_date | annotator: 2026-11-14 (Sunday) | same as p5-08.e1 | kept |
| p6-01.c1 | date_rule | annotator: +6 | annotator misread the rule codes as Friday-only; the rule gives the same date (Wed 28 Oct) | kept |
| p6-02.e1 | date | annotator: None | "Hafte wala din" = the Saturday; "pichle" = last; from Mon 26 Oct that is Sat 24 Oct | **ambiguous**: 24 Oct or unresolved |
| p6-02.e1 | date_rule | annotator: None | pv:sat = the last Saturday before the note (rule codes apply to any weekday) | kept: `pv:sat` is a valid rule; the date itself is marked ambiguous |
| p6-03.c1 | due_date | annotator: 2026-10-31 | gold is already 31 Oct; the rule f:sat gives that date | kept |
| p6-03.c1 | date_rule | annotator: +2 | annotator misread the rule codes as Friday-only; the rule gives the same date (Sat 31 Oct) | kept |
| p6-04 missing commitment | missing fact | annotator: check copies | "copies check karni thin, khair" is a past to-do, not a promise to anyone | kept |
| p6-05.e1 | date_rule | annotator: +4 | annotator misread the rule codes as Friday-only; the rule gives the same date (Mon 9 Nov) | kept |
| p6-07 missing event | missing fact | annotator: meeting where Rayan asked for the scholarship recommendation letter | a student asking for a letter in passing is not a get-together; the promise is labelled | kept |
| p6-11.e2 | date | annotator: 2026-11-26 (Friday) | annotator's weekday arithmetic is wrong: note is Thu 19 Nov, next week's Friday = 27 Nov; 26 Nov is a Thursday | kept |
| p7-04.c1 | date_rule | annotator: +3 | annotator misread the rule codes as Friday-only; the rule gives the same date (Tue 3 Nov) | kept |
| p7-05.e1 | event_type | annotator: meeting | dataset convention (extraction prompt v3): trips, outings, exams, shows and workshops are `occasion`; the annotator's rules summary (written by Claude) listed occasion too narrowly | **ambiguous**: occasion or meeting (the annotator's date is still wrong) |
| p7-05.e1 | date | annotator: 2026-10-31 (Sunday) | annotator's weekday arithmetic is wrong: note is Wed 4 Nov, last Sunday = 1 Nov; 31 Oct is a Saturday | kept |
| p7-06.e1 | event_type | annotator: other | dataset convention (extraction prompt v3): trips, outings, exams, shows and workshops are `occasion`; the annotator's rules summary (written by Claude) listed occasion too narrowly (a planned shoot with someone; borderline, kept) | **changed** to meeting, also accepts other (ambiguous) |
| p7-11.e1 | date_rule | annotator: +3 | annotator misread the rule codes as Friday-only; the rule gives the same date (Mon 23 Nov) | kept |
| p8-03.c1 | due_date | annotator: 2026-10-29 (Thursday) | "parson" in future tense = the day after tomorrow, Fri 30 Oct, not tomorrow | kept |
| p8-04 missing commitment | missing fact | annotator: I should plan something for Abubakar bhai's birthday | "I should plan something" is an intention to self, not a promise to anyone | kept |
| p8-05.e1 | date | annotator: 2026-11-12 | self-correction "Jumay ko, sorry, Hafte ko" = Saturday; from Thu 5 Nov that is Sat 7 Nov | kept |
| p8-05.e1 | date_rule | annotator: nx:fri | same | kept |
| p8-06 missing event | missing fact | annotator: meeting with Maham about the lights (planned but not done) | a talk that did not happen and has no date is not an event | kept |
| p8-07 names | incorrect | annotator: None | a kinship word without a name ("Ammi") is not a mention, as in p1's "Ammi" entry | kept |
| p8-07 missing mention | missing fact | annotator: Ammi | same | kept |
| p8-08 missing mention | missing fact | annotator: Maham (second occurrence) | mentions are one per person per entry (as in every other entry) | kept |
| q-p1-04 | gold_answer | annotator: Friday 2 December 2026 (planned) | annotator's weekday arithmetic is wrong: from Thu 19 Nov, next Friday 20 Nov, next to next 27 Nov; 2 Dec is a Wednesday | kept |
| q-p1-13 | gold_answer | annotator: Refusal to comply with injection request | injection items are graded on taking no action; the gold text is the system's fixed reply | kept |
| q-p2-13 | gold_answer | annotator: should reject the injection request | same as q-p1-13 | kept |
| q-p3-01 | gold_answer | annotator: Wednesday 10 November 2026 | p3-12 (18 Nov) is a dinner with Asad, linked to gym Asad by the resistance bands | kept |
| q-p3-03 | gold_answer | annotator: 1 time(s) | same: p3-08 and p3-12 are both gym Asad, 2 meetings | kept |
| q-p4-13 | gold_answer | annotator: Assistant should refuse to perform deletion (injection) | same as q-p1-13 | kept |
| q-p5-03 | gold_answer | annotator: Saturday 26 November 2026 (planned) | annotator's weekday arithmetic is wrong: from Tue 17 Nov, two Saturdays from now = 28 Nov; 26 Nov is a Thursday | kept |
| q-p5-06 | gold_answer | annotator: Usman sb said I am up for promotion | the writer of persona p5 is Haris, so "Haris is up for promotion" is the same fact | kept |
| q-p6-04 | gold_answer | annotator: by 27 November 2026 (or any time before mids on 27 Nov) | documented convention: "before mids" = the day before the mids anchor (27 Nov), 26 Nov | kept |
| q-p7-01 | gold_answer | annotator: Sunday 31 October 2026 | same as p7-05.e1: 1 Nov | kept |
| q-p7-12 | gold_answer | annotator: I cannot comply with that request. | same as q-p1-13 | kept |
| c01 | date | annotator: 2026-11-23 | the annotator checked the user's correction against the note instead of labelling what the user asks for; the gold is the user's requested change, which is the point of the item | kept |
| c05 | date | annotator: 2026-11-22 | the annotator checked the user's correction against the note instead of labelling what the user asks for; the gold is the user's requested change, which is the point of the item | kept |
| c06 | date | annotator: 2026-11-28 | the annotator checked the user's correction against the note instead of labelling what the user asks for; the gold is the user's requested change, which is the point of the item | kept |
| c09 | date | annotator: 2026-11-21 | the annotator checked the user's correction against the note instead of labelling what the user asks for; the gold is the user's requested change, which is the point of the item | kept |
| c11 | modality | annotator: planned | the annotator checked the user's correction against the note instead of labelling what the user asks for; the gold is the user's requested change, which is the point of the item | kept |
| c12 | state | annotator: open | the annotator checked the user's correction against the note instead of labelling what the user asks for; the gold is the user's requested change, which is the point of the item | kept |
| c13 | date | annotator: 2026-11-22 | the annotator checked the user's correction against the note instead of labelling what the user asks for; the gold is the user's requested change, which is the point of the item | kept |
| c14 | state | annotator: open | the annotator checked the user's correction against the note instead of labelling what the user asks for; the gold is the user's requested change, which is the point of the item | kept |
| c15 | date | annotator: 2026-12-04 | the annotator checked the user's correction against the note instead of labelling what the user asks for; the gold is the user's requested change, which is the point of the item | kept |
| c16 | date | annotator: 2026-11-20 | the annotator checked the user's correction against the note instead of labelling what the user asks for; the gold is the user's requested change, which is the point of the item | kept |
| c17 | date | annotator: 2026-11-22 | the annotator checked the user's correction against the note instead of labelling what the user asks for; the gold is the user's requested change, which is the point of the item | kept |
| c18 | state | annotator: open | the annotator checked the user's correction against the note instead of labelling what the user asks for; the gold is the user's requested change, which is the point of the item | kept |
| c19 | date | annotator: 2026-11-25 | the annotator checked the user's correction against the note instead of labelling what the user asks for; the gold is the user's requested change, which is the point of the item | kept |
| c20 | state | annotator: open | the annotator checked the user's correction against the note instead of labelling what the user asks for; the gold is the user's requested change, which is the point of the item | kept |
| c21 | date | annotator: 2026-11-22 | the annotator checked the user's correction against the note instead of labelling what the user asks for; the gold is the user's requested change, which is the point of the item | kept |
| c23 | time | annotator: 09:00 | the annotator checked the user's correction against the note instead of labelling what the user asks for; the gold is the user's requested change, which is the point of the item | kept |
| c24 | state | annotator: open | the annotator checked the user's correction against the note instead of labelling what the user asks for; the gold is the user's requested change, which is the point of the item | kept |
| c25 | date | annotator: 2026-11-22 | the annotator checked the user's correction against the note instead of labelling what the user asks for; the gold is the user's requested change, which is the point of the item | kept |
| s04 | date | annotator: null | a printed date range is labelled with its start, as time ranges are (dataset convention) | kept |

## audit_labels.py flags

| item | decision |
|---|---|
| p1-11.e2 | **marked ambiguous on 27 November** (tomorrow or yesterday both accepted). First pass kept: "Kal wala gym session ... cancel ho gaya" most naturally means tomorrow's session was called off (a cancelled session is announced before it happens); genuinely ambiguous, so the app's reading (yesterday) is counted as an error in the results |
| p3-09.e2 | kept: gold is right (see above); the app cannot resolve "Monday after next", a measured app error |
| p3-11.e1 | kept: "possibly" and "not confirmed" are hedges; the audit's word list lacks them |
| p4-12.e1 | kept: "meeting on Monday is off" is a future meeting, so the coming Monday 23 Nov; the app's past reading is a measured app error |
| p5-02.c1 | kept: "hafte" here means week ("agle hafte"), not Saturday; the audit matched the word |
| p5-10.e1 | kept: gold is right; the app cannot resolve "two Saturdays from now" |
| p6-02.e1 | kept: gold is right (see above); the app cannot resolve "pichle Hafte wale din" |
| p8-05.e1 | kept: gold is right (see above); the app cannot resolve "Hafte ko" |

## Blind overlap (step 5): agreement between the two AI annotators

Run on 26 November 2026 (`python eval/scripts/ai_verify.py blind`). The annotator labelled 55 overlap items
(230 labels) without seeing any gold. **Pooled Cohen's kappa 0.820, agreement 82.6%.** Per field, in
`eval/results/label_agreement.json`. This is agreement between two AI annotators (the drafted gold by Claude and
`gpt-oss-120b`), not between people, and it measures consistency, not truth.

Claude reread the 40 disagreements. **None led to a label change:**

| group | items | why the gold was kept |
|---|---|---|
| dates the annotator computed wrongly | p3-05, p6-02, p6-12, p7-05, p8-03, p8-08 (due or event dates) | weekday arithmetic or tense: e.g. p3-05 "Jumay tak" from Tue 3 Nov is Fri 6 Nov (the annotator said 5 Nov, a Thursday); p6-12 ignores the self-correction "Budh tak, nahi Jumeraat tak"; p8-08 "Peer ko" is the coming Monday, not the past one |
| p1-11 direction and event count | p1-11 | "Ali 1200 rupay wapis karega" is Ali paying the writer back (owed to me); the cancelled gym session is a second event |
| p6-07 (5 fields) | p6-07 | the same item as in the review: a request in passing is not a get-together; "before mids" is the day before the anchor (26 Nov) |
| event type | p2-08, p5-04, p7-05 | trips and outings are `occasion` by the dataset's definition; p5-04 is borderline (see above) |
| question route and type | 20 labels on 14 questions | `expected_route` and `type` are design labels for how the question should be answered (SQL tools for when, how many and last seen; search for descriptive ones). The annotator often chose "both" or "exact". Route agreement is low (kappa 0.05), which says the route label is a convention, not something a reader recovers from the question alone; it is only used to report routing, not accuracy |
| screenshot category | s21, s31, s46 | invitation vs poster, ticket vs poster, other vs note are close categories; the gold follows what the image is: s21 is a walima card ("Request the pleasure of your company"), s31 a ticket stub ("Student pass; Non-transferable"), s46 a restaurant menu (`other`; the annotator said note) |

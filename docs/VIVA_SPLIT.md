# Viva split

Each of us presents a part (E2), and each of us must be able to explain all of it (E3). This file says who
presents what, what each person reads to cover the other half, and 20 cross-questions each, with short
answers.

## Who presents what

| part | presenter | about | the second person must still explain |
|---|---|---|---|
| 1. Problem, product and live demo | both, as in [DEMO.md](DEMO.md) | 10 min | every step's rule (R2 to R9) |
| 2. Architecture and the AI vs code split | Mustafa | 3 min | why dates and identity are code |
| 3. AI components: extraction, agent, RAG, vision, Whisper | Mustafa | 4 min | how the agent routes and cites |
| 4. Evaluation: datasets, baselines, results, failures | Mustafa (results), Aleena (datasets and verification) | 4 min | what each number means and its n |
| 5. Frontend: screens, typed client, states | Aleena | 3 min | how Review builds the commit request |
| 6. Proposal: business, funding, risks, plan | Aleena | 3 min | cost per user and the funding fit |
| 7. Limitations and A4 plan | Aleena | 1 min | the 24 weaknesses in UNDERSTAND.md section 10 |

## A4 additions: who explains what

The A4 code was written with Claude Code (disclosed in the AI tool declaration). Each of us must still explain
every part below; the "explains" column is who leads the answer.

| A4 item | where in the code | decision | explains | the other must still say |
|---|---|---|---|---|
| Accounts and per-user data | `services/auth.py`, `routers/auth.py`, `frontend/app/login`, `components/AuthGate.tsx` | D89 | Mustafa | scrypt hashes, signed token, every route filters by the current user |
| File storage in the database | `services/storage.py` | D88 | Mustafa | why not Render's disk (wiped on redeploy) |
| **F7 weekly reflection** | `services/reflection.py`, `prompts/reflect_v1.md`, `frontend/app/reflection` | D90 | **Aleena (her proposal lead)** | code picks facts and counts; the model only words them; three checks reject a sentence |
| F6 reminder notifications | `services/notifications.py`, `services/mailer.py`, `.github/workflows` cron → `/jobs/*` | D90 | Aleena | stored once per fact, reason and date, so never repeated |
| F3 identity hint | `services/identity_hint.py`, `prompts/hint_v1.md`, "Ask AI for a hint" in `MentionDecider.tsx` | — | Aleena | the hint explains, the user still chooses (R5) |
| F4 "what did I originally say" | `fact_history` tool in `services/agent.py`, `prompts/agent_v5.md` | — | Mustafa | facts are versioned; old versions are kept (R4) |
| F5 more screenshot categories | `prompts/vision_v2.md`, `services/vision.py` | — | Mustafa | categories are checked, events still need review |
| F8 person overview | `services/history.py` (`overview`), `frontend/app/people/[id]` | — | Aleena | every number is computed by code and linked to entries |
| F9 better "done" matching | `services/corrections.py` (stems, synonyms, Roman Urdu verbs) | — | Mustafa | "gave back" and "returned" map to one word; with one open promise to that person, that one is meant; never applied silently |
| B4 retry for failed entries | `routers/entries.py` (retry), "Try again" on Capture/Review | — | Aleena | the text is kept; nothing half-saved |
| Move to Oregon | `DEPLOYMENT.md` | D92 | Mustafa | Gemini refused the Singapore region |
| A4 evaluation: retrieval, F7, robustness, human rating, production stats | `eval/scripts/*_eval.py`, `production_stats.py`, `eval/human_rating/` | D93 | Mustafa (results), Aleena (F7 and human rating) | what each number means, its n, and that labels are AI-made |
| Pitch and Lean Canvas | `docs/a4/pitch/` | — | Aleena (market, model, costs, funding), Mustafa (demo, evidence) | cost per user and the ask |

**Aleena, F7 first** (30 min): read `services/reflection.py` top to bottom, then `prompts/reflect_v1.md`, then
`backend/tests/test_reflection.py` (each test breaks one rule). Be able to say: which facts go in (confirmed,
current, that week), which sections exist, the three rejection rules (wrong or no refs, a number not in the facts,
an inference word), what happens on a rejection (that section falls back to the template), and the F7 result
(40 weeks, 230 facts, 100% coverage, 0 violations shown, 0% rejected: the checks never fired, so the unit tests
are the evidence they work).

## Aleena's crash course: backend, AI and evaluation (about 2 hours)

Read in this order. Times are reading time; stop at each "Remember" line in CODE_TOUR.md and say it aloud.

1. **UNDERSTAND.md sections 1 and 2** (15 min): the one-minute summary and the architecture diagram. Be able
   to draw it from memory: Vercel, FastAPI, Supabase, Gemini, Groq, Calendar.
2. **UNDERSTAND.md section 3** (25 min): the request flows. Follow 3.1 capture, 3.3 review and commit,
   3.5 ask and 3.6 corrections with the live app open beside you.
3. **UNDERSTAND.md section 4** (15 min): why it is designed this way. These are the viva's "why" questions.
4. **CODE_TOUR.md parts 2 to 4** (30 min): open each file it names: `extract.py`, `dates.py`,
   `identity.py`, `review.py`, `facts.py`, `agent.py`, `search.py`. Read the functions it lists, not the
   whole file.
5. **UNDERSTAND.md section 5** (10 min): every AI component, its prompt version and its fallback.
6. **UNDERSTAND.md section 6** (20 min) with `eval/results/results.md` open. For each component: the
   baseline, our number, n, and whether the run is complete. Memorise the three that matter most:
   - dates 97.8% vs 56.1% (96.4% vs 54.7% if the 5 ambiguous date labels count only their first reading);
   - identity: 0% wrong merges, but a lower F1 because it asks;
   - Q&A on 100 questions: agent 99%, SQL-only 81%, RAG-only 99%; 0% hallucination on unanswerable; unsupported
     claims 2.5% (agent) vs 7.5% (RAG-only), which is why the agent stays (D91).
7. **CODE_TOUR.md part 10** (5 min): predictions are stored apart from scores; rescoring after label fixes
   costs no API calls.

Practise saying these out loud:
- **"AI proposes, code decides, you confirm":** give one example of each.
- **Why the identity F1 is lower than the baseline's,** and why that's correct (R5).
- **What the Q&A latency is and why:** agent 15.7 s p50 and 40.6 s p95 on the laptop sample; in production
  (Render) p50 8.7 s for SQL questions, 11.9 s for search, 17.3 s for both. The model makes 2 to 4 calls in a
  row on the free tier with rate-limit backoff, the free server sleeps, and since D92 the API is in Oregon.
  The 8 s p95 target is missed, and we say so.

## Mustafa's crash course: frontend and business (about 1.5 hours)

**Frontend (45 min).** Open `frontend/` on main:

| file | what to know |
|---|---|
| `lib/api.ts` | every endpoint as a typed function; `ApiError` with `status` and `notBuilt` (501) |
| `lib/hooks.ts` | `useLoad` (load on mount, keep old data while reloading) and `useAction` (one action at a time, keeps its error) |
| `components/ui.tsx` | `Loading`, `ErrorState` (501 means coming soon, 503 means quota, a network error means the server is waking), `Empty`, `InlineError` |
| `app/page.tsx` | Capture: three tabs, image type and size checks, then Review or the failed message |
| `app/review/[entryId]/page.tsx` | builds the commit body: edits, rejected, keep, `mention_decisions`. Confirm is the only write. |
| `components/MentionDecider.tsx` | the candidate cards (R5): link, new person with a label, or ignore |
| `components/facts.tsx` | badges per fact type, the edit form, which sends only the changed fields |
| `app/ask/page.tsx` | answer styles per `answer_type`, citation links, the clarify picker, the inline correction card |
| `components/cards.tsx` | `SuggestionCard` (approve is the only calendar write) and `CorrectionCard` |
| `app/conflicts`, `app/reminders`, `app/settings` | keep A, keep B, both valid, edit; approve or dismiss; anchors, cloud notice, export, delete all |

Then read the PR review comments on pull requests 8, 9, 10 and 12 ([PR_REVIEW.md](../PR_REVIEW.md)).

**Business (45 min).** Read `docs/proposal/proposal.md`:
- section 10, the cost table, about US$0.53 per active user;
- the freemium plan;
- the four funding sources, NIC Islamabad first;
- the MVP and the Lean Canvas;
- section 11, risks and the four human approval points.

## 20 cross-questions for Aleena (about the backend, AI and evaluation)

1. **Why doesn't the LLM return dates?** Models get weekdays and relative dates wrong. It copies the phrase;
   `dates.py` resolves it against the recording time and anchors, or leaves it unclear.
2. **What happens if extraction returns invalid JSON?** Pydantic validation fails. One retry with the
   error, then the entry is marked failed and nothing is stored.
3. **How do you stop invented quotes?** Every source span, name and date phrase must be an exact substring
   of the entry text, or validation rejects it.
4. **Two Hamzas: what does the system do?** It never picks. With more than one exact candidate it asks,
   showing cards with the label and last seen. Context only orders the cards.
5. **Why is your identity F1 lower than exact match?** Asking counts as a miss in F1. Exact match guesses
   and made 2.3% wrong merges; ours made 0%.
6. **What is hybrid search?** pgvector cosine ranking plus Postgres full-text ranking, joined by
   reciprocal rank fusion. Only committed entries are searched.
7. **How does the agent decide SQL or search?** The prompt's routing rule: when, how many and last-seen
   questions go to SQL tools, descriptive ones to search, mixed ones to both. At most 5 tool calls.
8. **Can the agent invent an answer?** Citations not returned by a tool are dropped. With no valid citation
   the answer is "I don't know based on your entries."
9. **Can text inside an entry make it delete things?** No. All tools are read-only; the only write is a
   proposed correction the user must apply. 0 of 8 injection items became an action.
10. **Where are calendar writes possible?** Only in the approve endpoint. A test fails if any other module
    imports the calendar service.
11. **How do you avoid duplicate calendar events?** The event id is a hash of the fact's first version, so
    a second write collides; approval also locks the row.
12. **What is a superseded fact?** An older version. A correction or edit adds a new version and keeps the
    old one, with the change reason, for history.
13. **What does "few-shot beat zero-shot" mean here, and by how much?** F1 0.987 vs 0.975: a small gain,
    mostly on status updates and Roman Urdu.
14. **What is kappa and why do you need it?** Agreement beyond chance between two annotators on the same
    items. Ours are two AI annotators: the drafted gold (Claude) against blind labels from gpt-oss-120b on
    Groq. It shows consistency, not truth: two AIs can share blind spots. No person labelled anything.
15. **Why are your numbers an upper bound?** The labels were made and checked only by AI, and the same AI
    wrote the rules and the texts.
16. **How did you test transcription without recording anything?** On 25 English and 25 Urdu clips of real
    read speech from the public FLEURS benchmark. Code-mixed Urdu/English is not tested in A3.
17. **How do you run the evaluation on 500 free requests a day?** Every prediction is stored and keyed by
    input, model and prompt. Each run stops at 450 and resumes the next day.
18. **Why is Q&A slow, and what did you change?** Two to four sequential model calls plus database round
    trips. The intent check now overlaps the agent's first call, tools in one turn run together, and query
    embeddings are cached. We projected about 10 s p50, but the 30-question sample measured 15.7 s p50 and
    40.6 s p95. Production `calls` rows (A4) show p50 8.7 s for SQL routes and 17.3 s for "both", with p95
    above 40 s: the free tier's rate limits and sequential calls dominate. Fixes: paid tier, one-call SQL
    answers, streaming.
19. **What does the judge do?** A different model (3.1 Flash-Lite) grades fuzzy, partial and injection
    answers with a fixed rubric. Everything else is checked in code.
20. **What happens when the daily quota runs out in the app?** It falls back to `gemini-3.1-flash-lite`,
    and the `calls` table records which model answered.

## 20 cross-questions for Mustafa (about the frontend and the business)

1. **How does the frontend talk to the API?** Only through `lib/api.ts`, typed to the backend's schemas.
   `NEXT_PUBLIC_API_URL` is baked in at build time.
2. **What does the user see if the API is asleep?** "Can't reach the server... about a minute to wake up",
   with a retry. The keep-alive workflow prevents most of it.
3. **What does a 501 show?** "Coming soon" (`ApiError.notBuilt`), so unfinished endpoints don't look
   broken.
4. **How does Review build what it sends?** Only changed fields per edited fact, rejected fact keys, kept
   facts after an entry edit, and one decision per name the user changed.
5. **Why is Confirm the only write on Review?** R2: nothing becomes memory before the user confirms.
6. **How does the clarify picker work?** The answer has options. Clicking one re-asks the question with
   "Hamza (cousin)", which the backend resolves by the label.
7. **How are citations shown?** `[entry:12]` markers become links, and each cited entry is a card with its
   date and snippet.
8. **What happens after Approve?** The card shows "in calendar" and the inbox count refreshes. Only an
   approved suggestion reaches Google Calendar.
9. **How are conflicts resolved in the UI?** Keep A, keep B, both are right, or edit one side. Both values
   stay in history.
10. **What does Delete everything do?** It deletes all the user's rows after you type DELETE, and offers
    the calendar events it made for removal in Reminders.
11. **How is the frontend deployed?** A GitHub Action deploys a `git archive` with the owner's Vercel
    token: production on merge to main, a preview with a PR comment on each pull request.
12. **Why not Vercel's own Git integration?** The Hobby plan blocked commits by anyone but the owner on a
    private repo, so it was disconnected.
13. **What does it cost to run per user?** About US$0.53 a month at 500 users on paid tiers. Models are
    the largest share.
14. **Why paid tiers at launch?** The free tiers may use submitted data for training. Gemini's paid tier
    says it does not.
15. **What is the revenue model?** Freemium. Plus at about PKR 499 (US$3.99 abroad) a month: unlimited
    use, screenshots, the weekly reflection, export.
16. **Which funding source fits first and why?** NIC Islamabad: pre-revenue student teams with an MVP, and
    a reported equity-free grant. Then cloud credits, which pay for exactly what we consume.
17. **What is the MVP?** What A3 delivers: capture, review, identity, cited answers, commitments and
    approved reminders, on a public link.
18. **Who is the customer?** University students and young professionals in Pakistan who write in English
    and Roman Urdu; later parents and freelancers.
19. **What are the four human approval points?** Confirming facts, choosing a person, approving every
    calendar change, and applying a correction.
20. **What is the unfair advantage?** Structured, versioned memory with sources; code-checked dates and
    counts; Roman Urdu dates and Pakistani honorifics; a measured evaluation.

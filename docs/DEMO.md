# Live demo script, A4 (about 12 minutes)

Two presenters: **M** is Mustafa, **A** is Aleena. Both present; the rubric gives a member who is absent zero
(A4). One laptop drives the browser; the other person speaks and switches to the slides.

- **App:** https://recall-six-pearl.vercel.app
- **API:** https://recall-api-us.onrender.com (`/health`, `/docs`), Render service `recall-api-us`, Oregon (D92)
- **Demo account:** `DEMO_EMAIL` / `DEMO_PASSWORD` from `deploy.env` (ask Mustafa; never paste them into chat
  or slides). `backend/scripts/demo_reset.py` rebuilds this user in about two minutes and checks it (12/12).

**Audio is recorded live by us, in the room. No TTS and no pre-made clips.**

## What the demo data contains

`demo_reset.py` creates these entries (dates move with the day you run it):

- two different Hamzas: Hamza (uni), met twice, and Hamza (cousin);
- an overdue promise: the ML lab notes for Hamza (uni);
- an open promise: the internship form for Ali; Usman owes you 500 rupees;
- Cafe Lantern, recommended by Bilal;
- Ayesha's birthday on 2 December and on 12 December: **an open conflict**; her wish: a new phone cover;
- a tentative visit from Sara (no reminder); a planned project demo with Hamza (uni), Thursday 3 pm;
- a Hackspace Open Day poster (13 December, 2 pm), already approved into the test calendar;
- two entries waiting for review: "Had chai with Hamza after class today..." and "Kal Zainab ke saath dinner
  hai 8 pm...".

## The script

| time | who | do this | say or type | you should see | shows |
|---|---|---|---|---|---|
| 0:00 | M | Slide 1–3 of the pitch | "AI proposes, code decides, you confirm." | | G1 |
| 0:45 | M | Open the app; **Sign in** with the demo account | | Inbox: 2 entries to review, 1 conflict, reminders waiting. Accounts are new in A4: each user sees only their own data (D89) | B2 |
| 1:15 | A | **Capture → Voice**. Record a short note **live, in Roman Urdu/English**, then stop | e.g. "Aaj Bilal se Cafe Lantern pe mila, woh next Friday apna camera lend karega" | Review opens: transcript, Bilal linked, Cafe Lantern, a promise owed to you with a real date for "next Friday" | F1, F2 |
| 2:15 | A | Point at the highlighted source words; fix anything wrong; **Confirm** | | "Saved to your memory." Nothing was saved before this click (R2) | R2 |
| 2:45 | A | Inbox → "Had chai with Hamza". Amber card "Who is this? Choose below". Click **Ask AI for a hint** | | The hint explains which Hamza fits and why, but **does not choose**. Click **Hamza (uni)**, Confirm | F3, R5 |
| 3:30 | M | **Ask** | `When did I last see Hamza from uni?` | Today, citing the chai entry; the grey line shows the route (sql) and tools (`resolve_person, last_seen`) | F4 |
| 4:15 | M | Ask | `How many times did I meet Hamza from uni this month?` | A count from SQL with sources. The model never counts | R1 |
| 4:50 | M | Ask a correction | `The project demo is at 4 pm, not 3 pm` | A correction card, 3 pm struck out. Click **Apply** | F9 |
| 5:20 | M | Ask | `What did I originally say about the project demo time?` | The original "3 pm", from the fact history tool (`fact_history`, prompt `agent_v5`) | F4 (A4) |
| 5:50 | A | **Commitments** | | Overdue ML notes in red; Usman under "Owed to me" | F6 |
| 6:10 | A | **Reminders**: approve "Due: send the internship form (Ali)"; show the test calendar tab | | The event appears in the Recall test calendar only now (R3) | F6, R3 |
| 6:50 | A | **Conflicts**: Ayesha's birthday 2 vs 12 December; keep 12 December | | Both sentences shown; the losing reminder goes stale (R6) | F9 |
| 7:20 | A | **People → Hamza (uni)** | | Overview: times met, meetings by month, last seen, open promises, important dates, every line linked to its entry | F8 |
| 7:50 | A | **Reflection**: build last week's reflection | | Sections (who you saw, promises, coming up), each sentence citing its facts; counts from code, words from the model; no feelings or guesses (D90) | F7 |
| 8:40 | M | **Failure case 1, live** (below) | | | B4, G1 |
| 9:40 | A | **Failure case 2, live** (below) | | | B4, G1 |
| 10:40 | M | Evidence slide of the pitch; limitations | Urdu WER, latency, AI-made labels | | G1 |
| 11:30 | both | Questions | | | |

## The two failure cases (shown live)

**Failure 1: pure Urdu speech (M, about 1 minute).**
1. Capture → Voice. Speak one sentence in **plain Urdu** (not English words), for example about meeting Hamza bhai
   at home.
2. Whisper writes pure Urdu speech in Urdu script, and on 10 of 25 FLEURS Urdu clips in Hindi (Devanagari)
   script (WER 140.7% on those, 19.4% in Urdu script). Before D96 such an entry failed: the extractor quoted names
   in English letters, which are not in Urdu-script text, so the span check rejected it.
3. Now Recall converts the text to Roman Urdu (checked by code: letters, length, numbers) before extraction. Show
   the Roman Urdu transcript on Review and point at what can still go wrong: a name spelled differently from
   earlier entries, so identity resolution asks, or a misheard word. Fix it with **Edit text** (D43), or reject
   the wrong fact.
4. If the conversion fails its checks, the entry shows **could not extract** with **Try again**: it fails visibly
   and never invents facts. Code-mixed WER is not measured yet because it needs real recordings.

**Failure 2: a slow answer or a cold start (A, about 1 minute).**
1. Ask a mixed question that needs both SQL and search: `What did Bilal recommend and when did I last see him?`
2. Route `both` is the slowest path (production p50 17 s, p95 65 s). While it loads, point at the loading
   state: the page stays usable and nothing is resent.
3. If the server was asleep, the app shows "Can't reach the server. It sleeps when idle and takes about a
   minute to wake up" with a **Retry** button. If extraction fails on an entry (model error, quota, a recording
   with no speech), the entry is marked failed with **Try again** and the text is kept (B4).
4. Say: the free tier, rate-limit backoff and 2–4 sequential model calls cause this; the target was 8 s at p95
   and we miss it; paid tier and one-call SQL answers are the fixes.

To show **Try again** on demand: record two seconds of silence. The entry fails with "A model or network error,
or a recording with no speech. Try again, or edit its text."

## Who presents what

| part | presenter | time |
|---|---|---|
| Problem, solution, sign-in, Ask, corrections, fact history, failure 1, evidence | Mustafa | about 6 min |
| Voice capture, review, identity hint, commitments, reminders, conflicts, person overview, reflection, failure 2 | Aleena | about 6 min |

Both must be able to explain every step's rule (R1–R9) in the viva.

## Don't show live

Settings → **Delete everything** (it wipes the demo user), merge and split on the two Hamzas, sign-up with a
real email.

## Quota plan for demo day

The app key (`GEMINI_API_KEY`) has 500 requests per model per day, reset at 13:00 in Pakistan. The evaluation
uses its own key and never touches this one (D74).

| step | requests to the app key |
|---|---|
| `demo_reset.py` | about 2 |
| the script above | about 40 (two captures about 4, each question 4–6, the correction 3, the hint 1, the reflection 1) |
| a rehearsal | about 40 |

- Do not run `seed.py`, `e2e_live.py`, `smoke_voice.py` or any `verify_*.py` on demo day.
- Keep at least 100 app-key requests free; rehearse at most twice in the same quota day.
- If the main model's quota runs out, the app answers with the fallback model (D68).

## If something goes wrong

| problem | what to do |
|---|---|
| The first page is slow | The API was asleep. The keep-alive workflow pings it every 10 minutes (08:00–23:00 PKT) until 15 January 2027; otherwise open `/health` 5 minutes before |
| An answer takes more than 20 s | Keep talking (explain the route line); don't resend. After 60 s move on and come back |
| "Can't reach the server" after Capture | The entry is probably saved: open Inbox before recording again |
| Production is broken | Switch to the backup recording (`docs/submission/demo_backup/`, a machine run of the A3 script, labelled as such) and say so |

## Checklist

The day before:
- [ ] Rehearse out loud with a timer, both of us, including both failure cases; then `demo_reset.py`.
- [ ] No pushes to `main` after the reset (a deploy can change the demo data's files).

One hour before:
- [ ] `cd backend` and `python scripts/demo_reset.py`: all 12 checks ok.
- [ ] https://recall-api-us.onrender.com/health says `{"status":"ok"}`.

Ten minutes before, open: the pitch (`docs/a4/pitch/Recall_pitch.pptx`), the app's Inbox (signed in), Ask, the
Recall test calendar (next week and December). Zoom to 125%, notifications off, microphone allowed in the
browser.

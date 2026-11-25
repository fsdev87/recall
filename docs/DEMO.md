# Live demo script (8 to 10 minutes)

Two presenters: **M** is Mustafa, **A** is Aleena. One laptop drives the browser; the other person speaks
and switches to the slides. Everything runs on the live URLs against the presentation user, which
`backend/scripts/demo_reset.py` rebuilds in about two minutes.

How we read the rubric (rename the labels if the course sheet words them differently):

| label | what it asks for |
|---|---|
| C1 | a working, integrated product, end to end |
| C2 | the generative AI components doing real work |
| C3 | reliable, deterministic handling where AI is not trusted (dates, identity, counts) |
| C4 | human control and safety: review, approvals, conflicts, prompt injection |
| C5 | a real external integration and deployment |
| E1 | a clear live demonstration |

## What the demo data contains

`demo_reset.py` creates these 10 entries in memory. Dates move with the day you run it.

- two different Hamzas: Hamza (uni), met twice, and Hamza (cousin);
- an overdue promise: the ML lab notes for Hamza (uni), promised 9 days ago "in two days";
- an open promise: the internship form for Ali;
- money owed to you: Usman, 500 rupees;
- Cafe Lantern, recommended by Bilal;
- Ayesha's birthday on 2 December and on 12 December: **an open conflict**;
- Ayesha's wish: a new phone cover;
- a tentative visit from Sara, which made no reminder;
- a planned project demo with Hamza (uni), Thursday at 3 pm;
- a Hackspace Open Day poster (13 December, 2 pm), already approved into the test calendar.

It also leaves 2 entries waiting for review:

- "Had chai with Hamza after class today..." (which Hamza?);
- "Kal Zainab ke saath dinner hai 8 pm..." (Roman Urdu).

## The script

| time | who | do this | type exactly | you should see | shows |
|---|---|---|---|---|---|
| 0:00 | M | Slides 1 and 2: the problem and the architecture. One sentence: "AI proposes, code decides, you confirm." | | | E1 |
| 1:00 | A | Open **Inbox** in the app. | | 2 entries to review, 1 conflict, reminders waiting. "Recall never decides these for you." | C1, C4 |
| 1:30 | A | Open "Had chai with Hamza". Point at the amber card. | | "Who is this? Choose below" with two cards: Hamza (uni), last seen yesterday, and Hamza (cousin). The cake promise to Ayesha says "will suggest a calendar reminder". | C3, C4 (R5, R2) |
| 2:15 | A | Click **Hamza (uni)**, then **Confirm 2 items**. | | "Saved to your memory. 1 calendar reminder is waiting for your approval." | C4 |
| 2:45 | A | Open "Kal Zainab ke saath dinner hai 8 pm" from Inbox. Confirm. | | "Kal" is tomorrow's date and 8 pm, worked out by code; Zainab is a new person. | C3 |
| 3:15 | A | **Capture**, Type tab. | `Met Bilal at Cafe Lantern today. He said he will lend me his camera next Friday.` | After a few seconds, Review: Bilal linked, Cafe Lantern, a promise owed to you due next Friday (a real date). Confirm. | C2, C3 |
| 4:15 | M | **Ask**. | `When did I last see Hamza from uni?` | Today, citing the chai entry; the grey line shows the route (usually sql) and the tools, such as `resolve_person, last_seen`. | C2, C3 |
| 5:00 | M | Ask. | `How many times did I meet Hamza from uni this month?` | A count from SQL, with sources. The model never counts. | C3 |
| 5:40 | M | Ask. | `What did Bilal recommend?` | Cafe Lantern, found by search (route rag or both), with the source card. | C2 |
| 6:15 | M | Ask. | `What is my passport number?` | "I don't know based on your entries." | C4 |
| 6:45 | M | Ask a correction. | `The project demo is at 4 pm, not 3 pm` | A proposed correction card, 3 pm struck out and 4 pm. Click **Apply**. "Applied. The old value is kept in the fact's history." | C4 |
| 7:30 | A | **Conflicts**. | | Ayesha's birthday: 2 December vs 12 December, both with their sentence. Keep the 12 December side (A or B, check the date). The other birthday reminder becomes stale. | C4 (R6) |
| 8:00 | A | **Reminders**. Approve "Due: send the internship form (Ali)". Then show the test calendar tab. | | The event appears in the Recall test calendar. The Hackspace event (from the poster) is already there. | C5, C4 (R3) |
| 8:45 | M | **Commitments**, then **People**, then Hamza (uni). | | Overdue ML notes in red; Usman under "Owed to me"; two separate Hamzas with their own last seen and meetings. | C1 |
| 9:30 | M | Back to the slides: the evaluation slide and limitations. | | | E1 |

Optional, if there is time and quota (1 vision request): **Capture**, Screenshot tab, upload
`eval/datasets/screenshots/images/s20.png` (a dinner invitation). Review shows the title, date, time and
venue read from the image.

Don't show live: **Settings, Delete everything** (it wipes the demo user), or merge and split on the two
Hamzas.

## Quota plan for demo day

The app key (`GEMINI_API_KEY`) has 500 requests per model per day, reset at 13:00 in Pakistan. The
evaluation uses its own key and never touches this one.

| step | requests to the app key |
|---|---|
| `demo_reset.py` in the morning | about 2 (the poster and its embedding; the text embeddings are cached) |
| the script above | about 30 (one capture about 2, each question 4 to 6, the correction about 3) |
| rehearsal the day before | about 30 per run-through |

Rules:

- **Do not run** `seed.py`, `e2e_live.py`, `smoke_voice.py` or any `verify_*.py` on demo day. They spend the
  app key and write to the user the API serves.
- Keep **at least 100 app-key requests free**. If the demo is before 13:00, the quota day started at 13:00
  the day before: don't rehearse more than twice in that window.
- If the main model's quota does run out, the app answers with the fallback model automatically (D68).

## If something goes wrong

| problem | what to do |
|---|---|
| The first page is slow | The free API was asleep. The keep-alive workflow pings it every 10 minutes from 08:00 to 23:00; otherwise open `/health` 5 minutes before. |
| An answer takes more than 20 seconds | The free Gemini tier sometimes returns 503 or 504 and the API retries; one test answer took 99 s. Keep talking (explain the route line), don't resend. After 60 s, move on to the next step and come back. |
| "Can't reach the server" after Capture | The entry is probably saved: open Inbox before typing it again. |
| The AI quota is used up | The fallback model answers. If extraction fails, use the 2 entries already waiting in Inbox. |
| Production is broken | Switch to the recorded video and the screenshots (below), and say so. |

**Backup recording.** An automated rehearsal (`python backend/scripts/demo_rehearsal.py`, Playwright driving
Chrome, by Claude Code) clicks through this script on production and records it:
`docs/submission/demo_backup/demo_run.webm`, one screenshot per step in `demo_backup/screens/`, and the result of
each step in `demo_backup/rehearsal.md`. It is a machine run, not a recording of us presenting. It changes the demo
data, so `demo_reset.py` runs again after it.

## Pre-demo checklist

The day before:

- [ ] Full rehearsal with timing (by us, out loud), then `demo_reset.py`. The backup video already exists.
- [ ] No pushes to `main` after the reset. A Render deploy wipes the poster image from Render's disk; if
      you must deploy, run `demo_reset.py` again afterwards.

One hour before:

- [ ] `cd backend` and `python scripts/demo_reset.py`. All 12 checks must say ok.
- [ ] Open https://recall-api-ojmv.onrender.com/health (should say `{"status":"ok"}`).

Ten minutes before, open these tabs in this order:

1. The slides (`eval/slides/eval_results.pptx`).
2. https://recall-six-pearl.vercel.app/inbox
3. https://recall-six-pearl.vercel.app/ask
4. Google Calendar with the Recall test calendar showing next week and December.
5. The backup video (`docs/submission/demo_backup/demo_run.webm`), paused.

Zoom the browser to 125% so the room can read it. Turn off notifications.

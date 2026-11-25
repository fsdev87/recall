# Automated demo rehearsal

Run on 2026-11-25 22:48 against https://recall-six-pearl.vercel.app, following docs/DEMO.md. Screenshots are in `screens/`, the video is `demo_run.webm`.

| step | result | detail |
|---|---|---|
| 01 inbox | pass |  (3 s) |
| 03 review_hamza_confirmed | pass | picked Hamza (uni), saved (11 s) |
| 05 review_roman_urdu_confirmed | pass | 8 pm read: yes (10 s) |
| 07 capture_confirmed | pass | captured, reviewed, saved (14 s) |
| 08 ask_8 | pass | route sql · resolve_person, resolve_person, resolve_time_range, last_seen · 8.6 s (9 s) |
| 09 ask_9 | pass | route both · resolve_person, resolve_time_range, search_entries, count_meetings · 11.1 s (12 s) |
| 10 ask_10 | pass | route rag · resolve_person, search_entries · 6.5 s (7 s) |
| 11 ask_11 | pass | route rag · search_entries · 35.5 s (36 s) |
| 12 correction_applied | pass | proposed, applied (19 s) |
| 13 conflict_resolved | pass | kept 12 December (side B) (4 s) |
| 14 reminder_approved | pass | approved, written to the test calendar (4 s) |
| 15 commitments | pass |  (1 s) |
| 16 people | pass |  (1 s) |
| 17 hamza_uni_profile | pass | Last seen Wed 25 Nov 2026 · source · 3 meetings in the last 30 days (2 s) |

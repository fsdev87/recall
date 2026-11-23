# Pull request review, 24 November 2026

**All five pull requests were reviewed and merged with "Create a merge commit". None had a "Must fix" item.**
Each has one review comment on GitHub with the details.

## How each was checked

For every frontend pull request:

- CI green (frontend build, and the Vercel preview deploy);
- `gh pr diff` read in full;
- a production build of the branch in a separate worktree, run on localhost:3000 against the live API
  (previews are behind Vercel login, see below);
- checked against SPEC section 8 and rules R2, R3, R5 and R7, `lib/api.ts` types, and the loading, error,
  empty and 501 states;
- after each merge, the production deploy by GitHub Actions was awaited and the merged screens opened on
  https://recall-six-pearl.vercel.app against the live API. Nothing broke, so nothing was reverted.

## Verdicts

| PR | what it adds | verdict | merge commit |
|---|---|---|---|
| [#8](https://github.com/fsdev87/recall/pull/8) | app shell, Capture, Review | merged: solid; live capture to review to confirm worked | `c37da31` |
| [#9](https://github.com/fsdev87/recall/pull/9) | Ask, Commitments, Inbox | merged: live approve wrote one test event; Ask answered with citations | `1484eff` |
| [#10](https://github.com/fsdev87/recall/pull/10) | People, profiles, Timeline, entry detail | merged: both Hamzas apart, history and delete well explained | `9a67991` |
| [#12](https://github.com/fsdev87/recall/pull/12) | Reminders, Conflicts, Settings | merged: all 13 routes build; conflict buttons still to click through in rehearsal | `b6b6629` |
| [#13](https://github.com/fsdev87/recall/pull/13) | Assignment 3 proposal | merged: every number matches results.md, all 28 references exist, B1 to B10 covered | `5f546cc` |

Nothing was skipped.

## What Aleena should fix (all "nice to have", none blocks the demo)

In priority order for the demo:

1. `frontend/app/ask/page.tsx:70`: after about 25 s, replace "usually takes 5 to 20 seconds" with "The AI
   service is slow right now, still working. Please don't send it again." (A test answer took 99 s on the
   free tier.)
2. `frontend/app/page.tsx:65-85`: on a network error after Save, reload "Waiting for your review" and tell
   the user to check it before sending again (the entry may already exist).
3. `frontend/components/facts.tsx:78`: the badge "confirmed" on a pending event reads as "already saved";
   consider "happened" or a tooltip.
4. `frontend/app/review/[entryId]/page.tsx:359`: disable Confirm while a name is unresolved.
5. `frontend/app/conflicts/page.tsx:59`: use a neutral "Resolved" when `resolution` is missing.
6. `frontend/app/ask/page.tsx:97`: update the answer card after a correction is applied.
7. `frontend/app/people/page.tsx`: label relation and nicknames on the list.
8. `frontend/app/entries/[id]/page.tsx:224-233`: after deleting, say that calendar removals wait in
   Reminders.
9. `frontend/app/reminders/page.tsx:57-59`: check the test calendar's real name.

For the proposal (edit `proposal.md`, then `py docs/proposal/build_docs.py`):

1. Section 8.1: the latency fixes shipped on 24 November (D78). They are projected, not yet measured.
2. Table 11: "573 tests" is now 578.
3. Table 8: transcription "(to be recorded)".
4. Table 13: recheck the NIC grant and the Google for Startups tiers on the official pages.

## Two things found while reviewing

- **Preview links could not call the API** (CORS). Fixed on main (b74facf): the API now accepts this
  project's Vercel preview URLs. Previews are still behind Vercel Deployment Protection, so only someone
  logged in to the Vercel account can open them. Turning that off is the owner's choice (Vercel > recall >
  Settings > Deployment Protection).
- **The free Gemini tier sometimes stalls.** One question waited on a 504 and a 503 and answered after
  99 s. That is the provider, not the code: the API logs show the retries. DEMO.md has the plan for it.

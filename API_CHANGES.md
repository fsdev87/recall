# API changes

For whoever builds the frontend. Newest first. The exact types are always in `frontend/lib/api.ts`.

## 22 Nov 2026: screenshots work (P5), nothing returns 501 any more

- `createScreenshotEntry(image, recordedAt?)` takes PNG, JPEG or WebP up to 10 MB (415 and 413 otherwise).
  It returns an entry in `review` with one `screenshot_items` fact.
- On Review show `fileUrl(review.image_url)` beside the fields. The user edits or rejects that one fact
  with `edits` or `rejected`, exactly like the others.
- After commit a poster, invitation or ticket also has an event (and a place), plus a suggestion if the
  date is known. A recipe, note or "other" has neither. Changing the category at review changes this.
- `fields.date_text` is the date as printed. Show "date unclear" when `event_date` is null.
- Editing a screenshot's text (`editEntry`) gives 409: edit its fields.

## 22 Nov 2026: better answers (P4)

- `ask` can return 503 when the free daily AI quota is used up. The message can be shown as it is.
- Nothing else changed shape. Expect 5 to 20 seconds per question, so show a loading state.

## 22 Nov 2026: everything except screenshots works (P3)

- Only `createScreenshotEntry` still returns 501.
- `ask` now understands corrections and "I already sent them". With `answer_type: "correction_proposed"`,
  show `answer` and call `applyCorrection` or `dismissCorrection` with `correction.id`. For a birthday,
  `correction.field` is `month_day` and its values are `{month, day, year}`.
- With `clarify`, send the whole message again with the name replaced, e.g. "Hamza (cousin)".
  `options` can be empty when the question is which fact is meant.
- `getPerson` has a new `mentions` list: use those ids for `splitPerson` (`disambiguator` is optional
  unless the name is taken). `editPerson` accepts `add_aliases`.
- `editFact` returns the new version with a new id. Editing an old id gives 409: reload.
- A suggestion with action "update" may have no calendar event yet. Approving still works.
- `approveSuggestion` is safe to call twice. 502 means Google failed and the user can retry.

## 22 Nov 2026: review and commit work (P2)

**The review screen can be built now.** The flow is:

1. `createTextEntry` or `createVoiceEntry`. If the entry comes back with `status: "review"`, open Review.
   `"failed"` means nothing could be extracted: show the text and let the user edit it.
2. `getReview(id)` gives you everything for the screen.
3. `commitEntry(id, {...})` saves it. With no arguments it is "confirm all".

**What changed**

- `getReview`, `commitEntry`, `editEntry`, `listAnchors` and `setAnchorDate` no longer return 501.
- Commit accepts an empty body. All four lists are optional.
- A name with `resolution: "unresolved"` must be answered before commit, or the facts using it rejected.
  There are three possible answers in `mention_decisions`:
  - `link`: it is this existing person.
  - `new`: it is someone new. Send a short `disambiguator` ("cousin") when the name is already taken.
    You may also send `relation`. `display_name` is optional now, and defaults to the name as spoken.
  - `ignore` (new): it is not a person to remember.
- Two different people with one name in one entry ("Hamza from uni met my cousin Hamza"): their fact links
  have `shared: true`. Ask which person each such fact is about and send those facts in the decision's
  `facts`. An event can be given to both.
- `mention.candidates` also has `relation_hint` ("cousin"), handy as the default label for a new person.
- **When commit refuses,** you get status 422 and `detail` is a sentence you can show as it is, for
  example `Choose who "Hamza" is before confirming`. Nothing is saved in that case. 409 means the entry
  was already committed.
- **After editing an entry's text** the entry goes back to `review` and `getReview().diff` lists the
  added, changed and removed facts. A "changed" key is the new version, and its `supersedes_id` is the
  old one. Removed facts disappear on commit unless you send them in the new `keep` list.
- **Dates:** show "date unclear" when `date_resolved` is false. `date_phrase` is what the user said.
- **Audio and images:** `getReview` returns paths such as `/entries/12/audio`. Wrap them with the new
  `fileUrl(path)` before using them in `<audio>` or `<img>`. Files are lost when the API redeploys, so
  handle a 404.
- An entry's fact lists contain every version. Show `status === "confirmed"` (or `"pending"` during
  review) and keep the others for history.

**Already live:** the API is at https://recall-api-ojmv.onrender.com and Vercel sets
`NEXT_PUBLIC_API_URL` to it. It sleeps when idle, so allow a minute for the first request.

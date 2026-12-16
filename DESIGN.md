# Recall design system: transit wayfinding

The app reads like good signage: you know where you are, what waits on you, and where each fact came from.

## Colour (tokens in `frontend/app/globals.css`)
- `brand-*`: signal green. `900` navigation rail and tab bar, `600` primary action and links, `50`/`100` selected tints.
- `ink-*`: cool green-grey neutrals. `50` page ground, `200` borders, `400`/`500` secondary text, `900` text.
- `signal` (#f4b400): only for "waiting on you": inbox count, review stops, due-soon dates, the logo tile, highlighted source words.
- Red: overdue, conflicts, recording, errors. Fact-type badges use `Badge` tones.

## Type
Overpass (from highway signage) for everything, Noto Naskh Arabic for Urdu script. Page titles 30 to 36px extrabold; section titles 18px extrabold; body 15px; dates use tabular figures. No small uppercase labels above headings.

## Layout
- 1024px and up: fixed 240px rail with grouped links. Below: top bar and five bottom tabs (Capture, Inbox, Ask, People, More). Sticky action bars sit above the tabs.
- Content column up to 896px.

## Components (`frontend/components/ui.tsx`)
`PageHeader`, `Card` (8px radius, 1px border, no shadow), `Section`, `Button` (44px; 32px small), `Tabs` (segmented), `Badge`, `Route`/`Stop` (the signature: time-ordered things as stops on a line), `DateBlock` (big day, small month), `Empty`, `Loading` (skeleton), `ErrorState`.

## Rules
- Raw user text gets `dir="auto"`.
- Icons come from `components/icons.tsx`: 24px grid, 2px stroke.
- No side-stripe borders, gradients or decorative arrows.
- One authored motion: the ring around the record button while recording; reduced motion switches it off.

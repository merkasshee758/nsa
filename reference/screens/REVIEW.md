# Design review, 1440 px

Reviewed by hand against the craft rules in `reference/design-kit/library/craft/` (`dashboard-layout.md`, `product-ui.md`, `accessibility-baseline.md`, see `docs/DESIGN.md` section 6).

The `design-review` skill in the kit is a catalogue entry only. It points at an upstream project (garrytan/gstack) that is not in the kit, so it could not be run. This review is the manual equivalent. The checks that can be automated are in `frontend/tests/pages/design-review.spec.ts` and `dashboard.spec.ts`.

## Round 3: calendar, pop-up windows, links, dark mode
Screens: `dashboard-dark-1440x900.png`, `calendar-dark-1440x900.png`, `missing-popup-dark-1440x900.png`, `calendar-dates-selected-1440.png`.

Fixed:
- Calendar and rates: the page no longer scrolls at 1440 × 900 with every settings row open. The settings panel scrolls on its own; the month grid stays in place.
- Selected dates: the selection pill and the selected days use the accent colour, not the dark ink. The price-per-night input uses the normal text colour (it was white on glass).
- Long lists open in a pop-up window with its own scroll, not down the page: "What is still missing, and how the score works", "History", and "Identity history". Each closes with Close, Escape, or a click outside.
- Eighth tile, "Resources and links": main value counts what the listing uses ("1 villa", "1 boat, 1 captain"); status is "Done", or "Fix · N broken links". Its section lists every link (rates, policies, photos, spaces, resources), with broken ones flagged and the reason shown.
- Dark mode: a dark set of colour tokens, a switch in Settings (Light, Dark, Follow my computer), remembered in this browser. Every page and the style guide are checked for text contrast in both themes (WCAG AA, measured from the colours the page paints, including open pop-up windows).
- Dark mode fixes found by the check: secondary text on strong glass was too faint (raised); the ring's background track was invisible (now the track colour); the active sidebar item is a light accent tint in both themes.

Not changed:
- At 1280 × 800 the eight tiles sit in three columns, so the last row has two tiles.

## Round 2: listing dashboard redesign
Screens: `dashboard-1440x900.png`, `dashboard-1280x800.png`, `dashboard-1440x900-zoom90.png`, `dashboard-1440x900-zoom125.png`, `dashboard-1440x900-zoom150.png`, `dashboard-960x600-zoom150.png`.

Layout now: a summary card on the left (320 px at 1440; above the tiles on narrow screens) with a 140 px ring, the percentage inside, "Overall completeness" under it, "8 of 16 required items missing", and "Next to do" with its button. Section tiles on the right in 4, 3 or 2 columns, all the same height (120 px), each showing title, one main value, and a status tag with the warning count. Warning text moved out of the tiles.

Fixed:
- Ring labels, the house icon on the ring and the cover photo behind it are removed. The ring is one plain 140 px meter.
- Tiles are all the same height; warnings are no longer listed inside them.
- Tiles no longer repeat the count ("3 of 5" and "3 of 5 items") and the dots are gone.
- "Calendar and rates" main value reads "1 rate"; Spaces reads "2 spaces".
- "Next to do" sits in the summary card, not on its own row.
- Identities shares a row with Locations and Policies at 1440 (it had its own row before).
- The dashboard fits 1440 × 900 with no scrolling, and at 90%, 125% and 150% pixel density.
- Heading order: "Sections" and "Other listings" are h2 (they were h4 under h2).
- Tile status tags pass contrast: 5.3:1 to 6.9:1 against their tile background (4.5:1 needed).
- Drag handles and buttons are at least 24 × 24 px (WCAG 2.2 AA).

Checked and not changed:
- Real 150% browser zoom (960 × 600 CSS px): the summary card stacks above the tiles and the page scrolls. Nothing overlaps or is cut off. The one-screen rule applies only at 1440 × 900.
- 1280 × 800: three columns. Identities sits alone on the last row. Four columns would make the tiles too narrow for their text.

## Round 1 (earlier batch)

### Fixed
- Page background stopped at the first screen height, leaving a seam in full-page shots. The gradient now sits on the root.
- Accent colour was used for every link and for the decorative icons. Links are now ink with an underline; icons are ink-2. Accent appears at most twice per screen.
- Tags could wrap their words onto two lines. They no longer wrap.
- The calendar's "Prices per night" pill wrapped. It no longer wraps.
- The calendar's side panel repeated the page title. It is now "Settings".
- A dark card variant on the calendar screen is removed; the shared card is used.
- Season bars use the token colours; there are no inline colour styles left.

### Round 1 batch fixes (St. John list, items 1–11)
- Villa banner: "Mark all as villas" / "Review one by one"; one stay can be marked from the list. Undo message shows after undoing.
- "People" is now "Identities"; "People history" is "Identity history".
- Breadcrumb (workspace › listing › section) plus one Back button on section pages.
- "Pricing" is "Rates": "Calendar and rates", "Price details".
- Calendar page has no strip of other listings.
- Right-panel sections open one at a time.
- Min/max nights use the standard field.
- Shared `Select` arrow sits 12 px from the right edge.
- Calendar grid is two columns (an empty column from the removed strip made day cells move under the cursor). Month name is standard select size.
- Cancellation policy panel fits 1440 × 900 without its own scroll; title shortened to "Cancellation policy".

## Still open
- Several pages still lay out their own forms rather than the shared components.
- The Spaces page is long and scrolls, which is expected for a form; it was not held to the one-screen rule.
- Automated accessibility scanning (for example axe) is not installed. Adding it would be a new dependency, so it needs your approval first.

# Design system: NSA Task Force

This is the one look for every screen of the app. Every colour, size, radius, shadow and spacing value in the app
comes from the tokens in `frontend/src/index.css` (the `@theme` block, Tailwind 4's configuration). The page
`/#/style-guide` shows every component and state. The check `tests/frontend/test_tokens.py` fails if a page uses a
raw colour or spacing value outside these tokens.

## 1. The base: Glassmorphism

Chosen base: **Glassmorphism** (`reference/design-kit/library/design-systems/glassmorphism/`).

Why this one:

- The reference image the user kept (`reference/dashboard-example-light.png`) is a frosted, translucent dashboard. Glassmorphism is the same family, so the new look keeps what the app already had instead of replacing it.
- It is light and soft, which suits a work tool for a travel business. Its page colour is pale blue, and its text is dark blue-grey, so it reads calmly for long sessions.
- The other candidates were rejected: **Dashboard** is dark, cloud-platform styling (wrong mood for a light, soft tool). **Bento** is a layout pattern with no colour system of its own. **Booking iOS** is a phone app with navy and yellow branding and 44 pt touch targets built for a phone, not a desktop tool. **Airbnb** is the brand of a consumer travel site with a coral accent; we borrow only parts of it (listed in section 3).

Adjustments made to the base, and why:

| Change | From | To | Why |
|---|---|---|---|
| Accent colour | `#4f8cff` (too light for white text, 3.2:1) | `#2f5fd0` | White text on the accent must pass 4.5:1. The new value is 5.7:1. |
| Muted text | `#60708a` (4.4:1 on the lilac page) | `#4a566e` | Body text must pass 4.5:1 on every background. |
| Border radius | 16 / 24 / 36 px | 8 / 14 / 20 px | Glassmorphism's large radii are for marketing pages. Airbnb's 8 / 14 / 20 px is the scale for dense work screens. |
| Shadow | one soft blue glow | three soft layers, neutral ink | A single large glow looks like a marketing page. Three soft layers read as one lift. |
| Focus ring | blue 4 px halo | 2 px ink ring | Airbnb's rule (`airbnb/tokens.css`, focus ring): a dark ring stays visible over photos and tinted glass. |
| Text sizes | 12 to 76 px | 12 to 28 px | Product screens are dense. Display sizes above 28 px are not used. |

Taken from **Airbnb** (`reference/design-kit/airbnb/tokens.css`, `library/design-systems/airbnb/`):

- Hairline borders (`--border` idea): table rows and dividers use one solid hairline, `--color-line`.
- The focus ring rule above.
- Radii 8 / 14 / 20 px and a 9999 px pill for circles and tags.
- The calendar's selection and range treatment (`reference/airbnb-calendar/`): the start and end of a range are solid accent, days between are a soft tint. Day cells are square grid cells with clear hover and selected states.
- The rule that the accent appears at most twice per screen (`library/craft/color.md`, accent discipline).

## 2. Tokens

All values are in `frontend/src/index.css`. Names describe purpose, not hue (`library/craft/color.md`).

### Colour

| Token | Value | Use | Text contrast (on glass card) |
|---|---|---|---|
| `page-a`, `page-b`, `page-c` | `#e8e5fa`, `#cbcdf0`, `#f6dce7` | Page gradient, the background behind every glass surface | n/a |
| `glass` | white at 62% | Cards, panels, the sidebar | n/a |
| `glass-strong` | white at 82% | Table headers, selected rows, the calendar header | n/a |
| `glass-line` | white at 70% | Edge of glass surfaces | n/a |
| `line` | ink at 14% | Hairline between rows and zones (one per zone, `library/craft/product-ui.md`) | n/a |
| `ink` | `#14203a` | Names, headings, primary text | 13.8 to 15.0 |
| `ink-2` | `#33425c` | Secondary text, labels | 8.6 to 9.4 |
| `muted` | `#4a566e` | Hints, key facts, placeholders' neighbours | 6.3 to 6.8 |
| `accent` | `#2f5fd0` | The one accent: primary buttons, links, the selected day, the focus of a score | 4.9 to 5.3 (text); white on it 5.7 |
| `accent-hover` | `#264fb3` | Hover and pressed state of `accent` | white on it 7.4 |
| `accent-soft` | accent at 12% | Selected row, range between two dates, the info tag | 7.4 for `ink-2` on it |
| `on-accent` | `#ffffff` | Text on accent fills | 5.7 |
| `success`, `success-soft` | `#0e5c2f`, green at 12% | Good status and a successful save | 6.9 to 7.5 |
| `warn`, `warn-soft` | `#7a4a00`, amber at 12% | Pending, needs a look | 6.4 to 6.9 |
| `danger`, `danger-soft` | `#a31b12`, red at 12% | Errors, destructive actions | 5.6 to 7.1 |
| `track` | ink at 12% | Progress bar and score ring background | n/a (decorative) |
| `skeleton` | ink at 8% | Loading placeholder blocks | n/a (decorative) |

Accent discipline: at most two visible uses of `accent` on any screen (`library/craft/color.md`). Links count, so a
screen with a primary button uses plain `ink` underlined links. Status colour is always paired with a word
(`library/craft/product-ui.md`, records): a green tag says "Live", never only green.

### Spacing (4 px base)

Allowed values only: `0 1 2 3 4 5 6 8 12`, meaning 0, 4, 8, 12, 16, 20, 24, 32, 48 px. Any other `p-`, `m-`, `gap-`,
`space-` or `inset-` value fails the check. Off-grid numbers such as `p-1.5` are not allowed.

### Type

Font: `Inter`, then the system UI font (free; no download). Body leading 1.43 (Airbnb), tracking 0 for body and
+0.06em for ALL CAPS labels (`library/craft/typography.md`). Headings use `tracking-tight`.

| Token | Size | Use |
|---|---|---|
| `text-xs` | 12 px | Captions, tag text, the "as of" line |
| `text-sm` | 14 px | Body, labels, table cells, buttons (medium density) |
| `text-base` | 16 px | Airy body, form inputs on touch screens |
| `text-lg` | 20 px | Card titles, record names in lists |
| `text-xl` | 24 px | Page titles on small screens |
| `text-2xl` | 28 px | Page titles, stat values |

Weights: 400 body, 500 labels and buttons, 600 names and headings, 700 only for the page title.

### Radius

| Token | Value | Use |
|---|---|---|
| `radius-sm` | 8 px | Buttons, inputs, selects, small chips |
| `radius-md` | 14 px | Cards, table wrappers, day cells |
| `radius-lg` | 20 px | Side panels, the style-guide frame |
| `radius-pill` | 9999 px | Tags, circular icon buttons, the score ring track |

### Shadow and focus

| Token | Value | Use |
|---|---|---|
| `shadow-raised` | three soft layers, ink at 4% to 10% | Side panels, menus, anything that floats |
| `shadow-glass` | one thin layer, ink at 6% | Glass cards at rest |
| `shadow-focus` | 2 px ink ring with 2 px white gap | `:focus-visible` on every control |

### Layout widths

| Token | Value | Use |
|---|---|---|
| `width-sidebar` | 240 px | The left navigation (`library/craft/product-ui.md`: 240 to 280 px) |
| `width-panel` | 360 px | Side panels |
| `width-page` | 1180 px | Maximum width of the main work area (the glassmorphism container max) |

## 3. Density

Medium everywhere (`library/craft/product-ui.md`, medium row): controls 40 px high, body 14 px, cell padding
12 by 16 px, gaps 12 to 16 px. Settings and the calendar use the same density so one screen never mixes two.
Phone widths use the same sizes; nothing shrinks below 40 px high, so no control is smaller than the WCAG 2.2
AA target of 24 px and close to the 44 px AAA target.

## 4. Components

Each one is in `frontend/src/ui/` and appears on the style guide, in every state it has.

| Component | Kit source | States shown |
|---|---|---|
| `Card` | `glassmorphism` card, `airbnb` card radius | default, with title and hint |
| `Button` (`primary`, `secondary`, `quiet`, `danger`) | `airbnb` button 8 px radius, `library/craft/action-states.md` | idle, hover, focus, busy, success, failure, disabled-with-reason |
| `Tag` (`good`, `warn`, `bad`, `info`, `neutral`) | `library/craft/product-ui.md` status badge | every tone, with a word |
| `ScoreRing` | `dashboard-example-light.png` (the ring) | none, low, mid, high, full |
| `ProgressBar` | `dashboard-layout.md` (KPI) | empty, partial, full, with label |
| `StatCard` | `dashboard-layout.md` (KPI card: label, value, period, change) | with change, without change |
| `SidePanel` | `airbnb` panel radius and raised shadow | open, with close button |
| `Field` (text, long text, select) | `library/craft/form-validation.md`, `library/skills/app-form` | untouched, typing, saving, error, read-only |
| `Table` | `library/skills/app-table`, `library/craft/product-ui.md` | populated, empty, loading, long values |
| `RecordRow` | `library/craft/product-ui.md` (records: name, status, key fields, one action) | populated, status word, overflow |
| `DayCell` | `reference/airbnb-calendar/` | normal, today, outside month, selected, range, weekend, season colour |
| `PageHeader` | `library/skills/app-shell` (title says where the user is) | with actions, with text |
| `EmptyState` | `library/craft/state-coverage.md` (what, why, first action) | first use, no results, cleared |
| `LoadingSkeleton` | `library/craft/state-coverage.md` (skeleton the shape of content) | rows, card |

## 5. Rules that apply to every screen

- Follow `library/craft/product-ui.md`: no hero, no tagline; the page title says where the user is; one main work area.
- Every list, table or panel has five states: loading, empty, error, populated, edge (`library/craft/state-coverage.md`).
- Busy buttons keep their label and stay focusable; they show a spinner and say "Saving…" (`library/craft/action-states.md`).
- Words: plain English, action names on buttons ("Save changes", "Use these dates"), no jargon (`library/craft/ux-writing.md`).
- Nothing that looks like decoration: no blobs, no two-stop gradients on content, no emoji as icons, no invented metrics (`library/craft/anti-ai-slop.md`). The only gradient is the page background.
- Prices are whole cents and appear with the currency sign (`SPEC.md`).

## 6. Kit files used

| Kit file | What it decided |
|---|---|
| `reference/design-kit/NOTICE.md` | Licence: kit is MIT, craft and design systems are Apache-2.0. Kept with the kit; nothing in `reference/design-kit/` was edited. |
| `library/design-systems/glassmorphism/tokens.css`, `DESIGN.md` | Base palette, page feel, glass surfaces, font, container width. |
| `airbnb/tokens.css` | Hairline border, focus ring, radii, three-layer shadow, accent discipline, calendar selection. |
| `library/design-systems/airbnb/` | Calendar range treatment (with `reference/airbnb-calendar/`). |
| `reference/dashboard-example-light.png` | Glass KPI cards, score ring, quiet navigation rail. |
| `library/craft/product-ui.md` | Skeleton, density, records, tables, forms, data states. |
| `library/craft/dashboard-layout.md` | KPI card anatomy: label, value, period, change, "as of". |
| `library/craft/typography.md`, `typography-hierarchy.md` | Size steps, tracking, leading, ALL CAPS rule. |
| `library/craft/color.md` | Purpose-named tokens, accent cap, contrast minimums (checked, see section 2). |
| `library/craft/state-coverage.md` | Five states, form states, empty and error composition, loading thresholds. |
| `library/craft/action-states.md` | Busy button rules, `aria-disabled`, live status line. |
| `library/craft/form-validation.md` | Validate on blur, keep input on error, label above field. |
| `library/craft/ux-writing.md` | Plain words, action labels, error = what, why, what next. |
| `library/craft/accessibility-baseline.md` | Contrast 4.5:1 text and 3:1 controls, 24 px minimum target, visible focus, labels on inputs. |
| `library/craft/anti-ai-slop.md` | Ban on indigo accent (`#6366f1`) and palette-named classes, decorative gradients, emoji icons, invented numbers. |
| `library/skills/app-shell`, `app-table`, `app-form`, `app-detail`, `app-settings` | Shell with labelled places and `aria-current`; table toolbar, bulk bar, pagination; form sections; settings sections and danger zone. |
| `library/skills/design-review` | A catalogue entry only (it points at an upstream project that is not in the kit). The review was done by hand against the craft rules above and the results are in `reference/screens/REVIEW.md`. |
| `library/skills/shadcn-ui`, `ui-skills` | Catalogue entries only; no code was taken from them. |
| `library/skills/web-design-guidelines` | Its pinned rules file (`references/guidelines.md`) is missing from the kit, so it was not applied. |

## 7. Libraries

No new library was added. Icons stay hand-drawn SVG in `frontend/src/pages/icons.tsx`. Drag and drop keeps the
existing `@dnd-kit` packages. Nothing needed approval.

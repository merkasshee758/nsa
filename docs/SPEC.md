# NSA Task Force: Listing Enricher

**Owner:** Merkasshee Guillaume
**Written:** 2 December 2026
**Status:** Ready to build, Version 1 first

---

## 1. What this is

NSA Task Force is my own tool for turning incomplete scraped data into complete Jouvae listings.

I load a scrape file (JSON) I already have. The tool shows me every workspace and listing, scores how complete each listing is, and gives me tools to fill the gaps: printed PDFs of the page, screenshots, pasted text and photo links. When a listing is complete, I export it in the exact shape the Jouvae importer accepts (`seed-super`), and hand it to the team.

It replaces the enricher inside the team repo for my own work, because repairing that one would take longer than building this.

**Who uses it:** just me, on my own machine. No logins, no hosting, no team accounts in Version 1.

**The one contract that matters:** whatever this tool exports must match `reference/seed-super.json` and pass every check in `reference/accepted-values.json`. If the export passes, the tool is doing its job. The tool can store more than the importer accepts, but it must only export what the importer accepts.

---

## 2. Rules that apply to everything

1. **Everything must be free.** Only free and open-source software. No paid APIs, no paid services, no subscriptions, no API keys that cost money. If something needs a paid service to work, it is left out or made optional and off by default.
2. **AI is the last resort.** Use plain code (pattern matching, lookups, maths) first. AI only runs when I click a button for it, and it must be a free model running on my own machine (for example through Ollama). The tool must work fully with AI switched off.
3. **Nothing is saved or changed without me seeing it.** Anything the tool finds or guesses appears as a suggestion with **Use** and **Ignore** buttons.
4. **Every value remembers where it came from:** the original scrape, a PDF, a screenshot, pasted text, AI, or typed by me.
5. **Maths is done in code, never guessed.** Prices, totals, nights, date ranges.
6. **Plain English in the interface.** Show the team's friendly labels ("Vehicle Rental"), never internal codes (`vehicle-rental`), except on the Export page.
7. **Never commit or push.** See `AGENTS.md`.

---

## 3. Tech stack (all free)

| Part | Choice | Why |
|---|---|---|
| Back end | **Python 3.11+ with FastAPI** | Python is best for PDFs, images and maths |
| Saving | **SQLite** (one file in the project folder) | No server, works offline, easy to back up |
| Front end | **React with Vite and TypeScript** | Matches what the Jouvae team uses |
| Styling | **Tailwind CSS** | Quick to match the reference look |
| PDF text | **pdfplumber** | Reads the real text inside printed PDFs |
| Text from images | **RapidOCR** (or Tesseract) | Free OCR that runs on my machine |
| Images | **Pillow** | Resizing, cropping calendar screenshots |
| Map | **Mapbox GL JS** (light style, and dark style in dark mode) | Map display and draggable pins. Exception to the free-only rule, approved by Merkasshee: uses his own public token from `.env` as `VITE_MAPBOX_TOKEN`. Never used for geocoding and never used to store coordinates. Without a token the map area shows a clear message instead |
| Address to coordinates | **Nominatim (OpenStreetMap)** | Free. Must respect their limit of 1 request per second and send a proper user agent. Results are cached so the same address is never looked up twice |
| Optional AI | **Ollama** with a free local model (text and vision) | Off by default. Only used when I click "Ask AI" or "Sort photos with AI" |
| Tests | **pytest** (back end) and **Playwright** (pages) | Same testing style Tony uses |

Mapbox is the one approved exception to the free-only rule (see `AGENTS.md` rule 2). Its token is private: it lives in `.env` and is never printed, logged or committed. Address lookup does not use Mapbox.

Run it locally with one command each: `make backend` and `make frontend` (or a single `make dev`).

---

## 4. The data model inside the tool

The tool stores data in the **same shape as the team**, so export is a straight conversion. See `reference/tony-diagram-villa-ferry.png` for the picture Tony and I drew.

| Thing | What it is | Examples |
|---|---|---|
| **Workspace** | A business | Ultimate Villas, Island Express Ferry |
| **Identity** | A person who owns or manages the workspace | Owner with email and phone |
| **Resource** | Something that gets booked or used | A villa, a Jeep, a ferry, a captain, a trail |
| **Space** | A resource inside another resource | Bedroom 1 inside the villa, en-suite inside Bedroom 1, pool, kitchen |
| **Amenity** | A feature on a resource or space | AC in Bedroom 1, industrial stove in the kitchen |
| **Rule** | Price, availability or policy | $550 per night in high season, cancellation, check-in 3 PM |
| **File** | A photo or document | bedroom-2.jpg |
| **Listing** | What a guest books | "Belle Vue Villa Stay" |
| **Relationship** | A link between any two of the above | listing to rule, photo to bedroom |

Spaces sit inside their building in a `spaces` list, exactly as in `reference/seed-super.json`. Nesting can go at most three levels deep (house, bedroom, en-suite).

**Extra things the tool stores that the importer does not (yet):**
- Where each value came from (source) and when
- The source sentence that proves an extracted value
- Photo type (cover, exterior, interior, view, amenity close-up, logo)
- Photos linked to a workspace or an amenity
- Photo permission (allowed for launch or not)
- Amenity confidence: **verified** (confirmed by owner or partner) or **claimed** (copied from a listing)
- Listing status: not started, in progress, ready, exported
- Full history of every change

These are kept for when the platform supports them. On export, anything the importer does not accept is left out and listed in the export report.

---

## 5. Getting data in

### 5.1 Scrape JSON (Version 1)

- Load any JSON file with `schema_version` and `workspaces`.
- Must read **both** shapes I already have:
  - the older shape (`country` field, amenities as separate rows linked by relationships, rooms as resources with `type: room`)
  - the seed-super shape (`country_code`, `kind`, `subkind`, `spaces`, amenity objects)
- Samples of my real files are in `tests/fixtures/`.
- Handles big files (my USVI file has 4,906 villas). Load in the background and show progress. Never freeze the page.
- On load, every listing gets scored straight away (section 6).

### 5.2 Reading descriptions (Version 1)

My scraped descriptions hold most of the missing information in plain text, for example:

> "8 guests · 3 bedrooms · 4 beds · 3 baths ... ROOM AMENITIES Ceiling Fan Hairdryer In Room Safe Washer/Dryer In Unit Television Balcony/Patio"

Plain code (no AI) pulls out:
- Guests, bedrooms, beds, bathrooms
- Bed types (king, queen, twin)
- Check-in and check-out times
- Amenities, matched against the amenity list in `reference/accepted-values.json`, including other spellings ("WiFi", "wireless internet" all mean `wi_fi`). Keep the synonym list in its own editable file.
- Minimum stay, pets, smoking, age limits
- Fees and taxes mentioned in the text (for example "$25 per night energy tax")

Each finding becomes a suggestion and stores the sentence it came from.

**If two sources disagree** (description says 3 bedrooms, room records show 4), show both and let me pick. Log the mismatch.

### 5.3 Printed page as PDF (Version 2)

- I open the listing in Chrome, expand "Show more" and "Show all amenities", then print to PDF.
- I drop the PDF on the listing. pdfplumber reads the text, then it is handled exactly like pasted text (5.2).
- Photos are **not** taken from the PDF (they print small or blank). Photos come from the JSON or pasted links.
- Show a tip next to the drop box: "Open 'Show more' and 'Show all amenities' before printing."

### 5.4 Pasted text (Version 2)

- A text box: I paste a whole page or a description and tag it (description, house rules, amenities, prices, anything).
- Handled the same way as 5.2.

### 5.5 Screenshots (Version 2 for normal ones, Version 3 for calendars)

- I drop an image and tag it: **page**, **calendar**, or **total for stay**.
- **Page:** OCR reads the text, then it is handled like pasted text.
- **Calendar and total:** see section 8.

### 5.6 Photo links (Version 2)

- A box where I paste one or many image URLs.
- Each becomes a file in the photo library for that workspace.
- Only `https` links are allowed (the importer refuses anything else).

---

## 6. Completeness score

Every listing shows a percentage and a status.

**How the score works**
- Each listing type has a checklist of **required** items and **nice-to-have** items.
- Required items count for 70% of the score, nice-to-haves for 30%.
- A listing is only marked **Ready** when every required item is filled, whatever the percentage.

**Required for every listing**
- Name
- Category and type (from `reference/team-vocabulary.json`)
- Location with latitude and longitude (a listing with none falls back to the head office on the map, so always flag it)
- At least one meeting point or pickup point
- At least one photo
- At least one price rule (value in cents, currency, frequency)
- A cancellation policy (the importer refuses a bookable listing without one)
- A public access policy
- Owner contact (email or phone)
- Description (cleaned, see 10.7)

**Extra required items by kind of listing.** These come from the team's own "patterns" in `reference/team-vocabulary.json` (each listing type belongs to one pattern):

| Pattern | Used by | Extra required items |
|---|---|---|
| **stay** | rental (villa, cabin, condo), hotel, hostel, campsite, liveaboard | Capacity (guests), bedrooms, bathrooms, price per night or per stay, check-in and check-out times |
| **departure** | tour, class, food experience | Duration, meeting point, group size, price per person or per group, departure times |
| **exclusive** | charter, private tour, venue, chartered flight | The boat, vehicle, guide or venue, capacity, price per hour, day, block or group |
| **transport** | taxi, shuttle, water taxi, private transfer, scheduled flight | The vehicle or vessel, pickup and dropoff points, price per seat, trip or distance |
| **self_drive** | vehicle rental, vessel rental, equipment rental | Make, model, year, seats, transmission, fuel, pickup point, pickup and return hours, price per hour, day or week, minimum driver age |
| **dispatched** | spa, chef, catering, housekeeping and other services | The staff member or service, service area, price per hour, service or person |
| **admission** | event, attraction, day pass | Date or opening hours, the venue or place, price per ticket |
| **covers** | restaurant, bar, cafe, food truck | Opening hours, cuisine, price per cover, per person or menu |

**Nice-to-haves (all types):** rooms or spaces with their amenities, photos on each room, seasons, extra details for the type (cuisine, vehicle class, activity kind, setting, intensity and so on from the facet lists), accessibility, reviews.

**Bookable listings.** Price, cancellation policy and the pattern price items are required only when a listing is bookable (`is_bookable` true). A listing that is not bookable must have no price rule, and it is scored without the price items. If the file does not say, the type decides, and the flag is marked "guessed": stays, rentals and tours are bookable; restaurants, bars and cafes (covers) and events are not.

**Standard access policy (bulk action).** One action adds Jouvae's standard public access policy ("Public listing", type policy, subtype access, value "public") to every listing in an import that has no access policy. It is logged once with a count, recorded with the source "bulk: standard access policy", and can be undone as one step. A listing that already has an access policy is never touched.

**Workspace score:** "3 of 5 listings ready", plus the average percentage.

---

## 7. Photos

### 7.1 Photo library
One place per workspace holding every photo: from the scrape, from pasted links, and any I add later. Each photo shows its thumbnail, where it came from, what it is connected to, its photo type and its permission.

### 7.2 Connect a photo to anything
A photo can link to one or more of: **workspace**, **resource** (villa, Jeep, ferry), **space** (Bedroom 2, kitchen, pool), **amenity** (the sofa, the hot tub), **listing**.

When connecting, I choose the **photo type**: cover, exterior, interior, view, amenity close-up, logo. Only one cover per listing.

### 7.3 Photo sorting screen
- All photos in a grid, and the workspace's resources and spaces down the side (House, Bedroom 1, Bedroom 2, Kitchen, Pool, Exterior).
- Drag or tap a photo onto a space. One photo can go to several.
- If rooms are missing (the description says 3 bedrooms but there are no room records), offer to create Bedroom 1, 2 and 3 as spaces first, so photos have somewhere to go.

### 7.4 Suggestions
Without AI, guess from the file name, caption or alt text ("bedroom-2.jpg", "Master suite") and from the order of photos on the original page.

With AI switched on (Version 3, local and free): suggest the room type (bedroom, bathroom, kitchen, pool, exterior) and spot amenities in the picture. For example, if it sees a sofa in Bedroom 2 and no sofa is listed, it asks "Add sofa to Bedroom 2?" It never picks *which* bedroom on its own, it asks.

### 7.5 Permission
Every photo is marked **allowed for launch** or **not allowed**, based on its source. Tony's rule: only photos from partners who have given permission (Island Roots, Booking Manager, Inter-Island Boat Services, Ultimate Villas, the car rental partner, Caribbean Seashells, Tim's older listings). Photos from Airbnb are automatically **not allowed**. The approved list is editable in Settings.

### 7.6 On export
- Every photo is linked to its **listing** (that is the only way photos show on the platform today).
- Photos are also linked to their **resource or space** (the importer currently skips these, but they will work once the platform supports them).
- Photos on a workspace or amenity, and the photo type, are not exported yet. They are listed in the export report.

---

## 8. Prices and the calendar

### 8.1 Calendar screenshot (Version 3)
1. I drop a screenshot and tag it **calendar**.
2. The tool reads the month name, each day number and each price (OCR first, local AI only if OCR fails and I allow it).
3. It builds a list of every date and its price, and spots crossed-out days as blocked.
4. It groups the dates into ranges: "1 to 14 Dec, $400", "15 Dec to 15 Apr, $550", "Friday and Saturday, $450".
5. It turns the groups into season rules in the seed-super shape (`season`, `season_start`, `season_end`, `applicable_week_days`, `blocked_start`, `blocked_end`, `min_days`).
6. **It shows its working before saving:** "I read 31 days, 3 price levels, 4 blocked days." Every number can be corrected right there.
7. Several screenshots (different months) can be combined into one calendar.

### 8.2 "Total for your stay" screenshot (Version 3)
Reads nights, nightly price, cleaning fee, service fee and taxes, checks they add up to the total, and divides back to a nightly price. If the numbers do not add up, it says so instead of guessing.

### 8.3 Price rules
- Prices are stored in **cents** as whole numbers (40000 = $400.00), exactly like the importer. The screen always shows dollars.
- Currency is a 3-letter code (USD, XCD).
- Frequency must be one the importer accepts: per_night, per_day, per_hour, per_person, flat.

**Pattern price units and the frequency each one is saved as** (used by the completeness score, section 6):

| Pattern unit | Saved as | Notes |
|---|---|---|
| per_night | per_night | |
| per_stay | flat | |
| per_person | per_person | |
| per_ticket | per_person | |
| per_seat | per_person | |
| per_cover | per_person | |
| per_group | flat | |
| per_trip | flat | |
| per_hour | per_hour | |
| per_day | per_day | |
| per_week | no matching frequency yet | flagged in the report |
| per_distance | no matching frequency yet | flagged in the report |
| per_block | flat | |
| per_service | flat | |
| menu_priced | no price rule needed | menu-priced listings need no price rule; the covers price item is not required |

A unit with no matching frequency can never be met from a file, so a checklist item that needs only that unit can never pass.

**Attributes the checklists read** (kept in the main resource's `attributes` object): `duration` (tours), `service_area` (services), `cuisine` (restaurants and other covers), `make`, `model`, `year`, `transmission`, `fuel`, `seats` is the resource capacity, and `min_driver_age` (vehicle and vessel rentals).

**Opening hours and event dates** use fields that already exist: opening hours are the check-in and check-out times on a rule; event dates are the season start and season end on a rule.

### 8.4 Price sanity checks
Flag, do not block:
- A stay under $30 or over $20,000 per night
- A car rental under $15 or over $1,000 per day
- A price that looks like dollars typed into a cents field (for example 400 instead of 40000)
- High season cheaper than low season
- Overlapping seasons with different prices

Tony's rule: prices must be exact, because a wrong price means a wrong booking confirmation.

---

## 9. Pages

The look follows `reference/style-reference.png`: **light**, deep blue sidebar, white cards on a very light grey background, blue buttons and links, coloured status pills (green Ready, blue In progress, red Missing).

**Matrix background effect:** faint pale-blue characters drifting down behind the cards in the main area only (not the sidebar). Must stay light on the machine: one canvas, about 15 frames per second, pauses when the tab is hidden, switches off when the system is set to reduce motion, and has an on/off switch in Settings.

**Sidebar:** Dashboard, Imports, Workspaces, Listings, Photo library, Export, Log, Settings.

### 9.1 Dashboard
- Four stat cards: Workspaces, Listings, Ready, Needs work
- "Continue where you left off" card: the last listing I worked on, its score, and a button that takes me back to the same section
- Recent activity (last 10 log lines)

### 9.2 Imports
- Drop zone for JSON files
- List of past imports: file name, date, workspaces, listings, percent ready
- Import progress while loading

### 9.3 Workspaces
- Search by name, filter by country, type and status ("not ready" is the to-do list)
- Each workspace row opens to show its listings with score bar, percentage and what is missing
- Possible duplicates shown with a warning (see 10.3)

### 9.4 Enrich a listing (the main page)
Three columns:
- **Left, checklist:** every required and nice-to-have item, ticked, missing or partly done, with the percentage at the top.
- **Middle, the listing:** sections for Basics, Rooms and spaces (as a tree: House, then Bedroom 1, then en-suite), Amenities per room, Price and calendar, Photos, Rules, Location (map with draggable pin), Owner contact. Missing items are marked where they belong. Suggestions appear in yellow boxes with **Use** and **Ignore**.
- **Right, enrich tools:**
  - **Search this name:** opens a web search for the listing name in a new tab
  - **Drop printed PDF**
  - **Drop screenshot** (tag: page, calendar, total)
  - **Paste page text**
  - **Paste photo links**
  - **Sort photos**
  - **Ask AI** (last resort, off unless enabled in Settings)
- Top bar: Save button, "Saved" or "Saving…" note, status, Preview button.

### 9.5 Guest preview
The listing as a guest would see it, in this order:
1. Photos (cover first, then by room)
2. Name, guests, bedrooms, bathrooms, and price ("from $400 per night")
3. Calendar with the price on each date, blocked dates crossed out, minimum nights
4. Rooms and their amenities, rules and cancellation, map, host

Anything missing is marked in red right where it would appear.

### 9.6 Photo library
See section 7.

### 9.7 Export
See section 11.

### 9.8 Log
See section 12.

### 9.9 Settings
- Approved photo sources
- Amenity synonyms
- AI on or off, and which local model
- Matrix effect on or off
- Backup and restore the database

---

## 10. Checks and helpers

### 10.1 Saving and resuming
- **Autosave** on every change. A "Saved" or "Saving…" note at the top.
- A **Save** button to mark a finished point on purpose.
- **Continue where you left off:** remembers the last listing and section.
- **History** per listing: every save is kept. I can see what changed and when, and undo.
- Nothing is ever lost when a tab closes or the app crashes.

### 10.2 Statuses
Each listing is: not started, in progress, ready, or exported. Changing a ready listing after export puts it back to in progress.

### 10.3 Duplicates
Spot likely duplicates (same or very similar name in the same area, or coordinates within about 50 metres) across workspaces and sources. Offer to merge, choosing which value wins for each field. Log every merge.

### 10.4 Refreshing a scrape
When I import a newer scrape that contains workspaces I already have:
- New information fills empty fields.
- **Anything I edited or approved by hand is never overwritten.**
- Where the new scrape disagrees with my edit, flag it as a conflict for me to choose.

Refresh rule (confirmed by me):
- Values I edited or approved by hand are never changed. A conflict is shown instead.
- Values that came only from an older scrape get the newer value as a suggestion, with an "accept all updates from this import" button.
- Every change is logged so it can be undone.
- Version 1 keeps the simpler rule: imports fill only empty fields. The refresh rule above is for later.

### 10.5 Map and coordinates
- Turn an address into coordinates with Nominatim (free, cached, 1 request per second).
- Show a map with a draggable pin to correct it.
- Latitude and longitude always come as a pair.
- Country is always a 2-letter code (LC, VI, VG, AG, AI).
- Flag any listing or workspace with no coordinates.

### 10.6 Owner contacts
- Owner contact is a required item.
- A "To contact" list of workspaces with no email or phone, so I can chase them.
- My last run had 309 of 324 owners without an email, so this list matters.

### 10.7 Cleaning descriptions
- Strip page leftovers from scraped text (for example "The spaceSuite Details View Floor PlanSize1437").
- Keep the original next to the cleaned version.
- Mark descriptions copied word for word from another site, with an option to rewrite in my own words (by me, or local AI if switched on). Copying another site's text word for word should be avoided in what goes live.

### 10.8 Verified vs claimed amenities
Every amenity is **claimed** unless confirmed by the owner or an approved partner. Important ones (drinkable water, pool fencing, wheelchair access) should show the difference clearly, because of the compliance point Tony raised on 28 November.

### 10.9 Bulk actions
Select many listings and apply the same thing at once: a cancellation policy, an owner contact, a photo permission, a status.

---

## 11. Export

1. Pick the listings to export (default: everything marked Ready that has not been exported, or a whole workspace).
2. The tool builds the file in the exact shape of `reference/seed-super.json`:
   - `schema_version` then `workspaces`, nothing else at the top
   - Rooms as `spaces` inside their building, each with `parent_id`
   - Amenities as objects `{ key, quantity, details }`
   - **Every link written as a relationship row.** The importer only links things through `relationships`. A listing needs `listing > rule` for every rule and `listing > resource` for every resource (with `role`), even if `rule_ids` and `composition` are also present
   - Photos linked to the listing and to their resource or space
3. Run every check from `reference/accepted-values.json` before saving:
   - Allowed values for category, type, kind and subkind, rule type, frequency, location roles, identity relations
   - Allowed relationship pairs only
   - Every id unique, every relationship pointing at something that exists
   - Prices whole numbers in cents with a 3-letter currency
   - Every bookable listing has a cancellation policy
   - Latitude and longitude together or not at all
   - Photo links `https` only
   - No seats as resources (seats go in the vessel's `seat_map` attribute)
   - Nesting at most three levels
4. Show an **export report**: how many workspaces, listings, resources, rules and photos; anything left out and why (for example photos on a workspace, photo types, unapproved photos).
5. Save the file with a date and time in the name.
6. Mark the exported listings as **exported**.

### 11.1 Bringing back the importer's results
After I upload the export to the real importer, I can load its result (created, skipped, failed, and the reason for each row) back into the tool. Each result is attached to its listing, so I see "skipped: no cancellation policy" right on the listing, and the log records it.

---

## 12. Activity log

Every action gets one line, kept forever, never edited or deleted.

**Each line records**
- Date and time (my local time and UTC)
- What happened: import, edit, suggestion used, suggestion ignored, save, merge, export, importer result, error
- Which workspace, listing and field
- Old value and new value
- Where the new value came from (scrape, PDF, screenshot, pasted text, AI, me)
- For errors: the exact message, the file and the record it hit

**On the Log page**
- Filter by date, workspace, listing, action and "errors only"
- Search
- Download as CSV

**What must always be logged**
- Every file loaded and how many records it held
- Every record that could not be read, and why
- Every value the tool changed, and every suggestion I used or ignored
- Every export, with its file name and counts
- Every importer result loaded back in
- Every crash or unexpected error

---

## 13. Testing

As Tony asked on 28 November: **one permanent test file** that covers good workspaces, bad workspaces and missing links, run every time something changes. Never rely on throwaway test files.

- `tests/fixtures/` holds small samples of my real data (three workspaces from each of my two files).
- Add a hand-made fixture with deliberate problems: missing price, missing cancellation policy, a photo linked to a room that does not exist, a seat as a resource, a price in dollars instead of cents, a listing with no coordinates, a duplicate villa.
- Back-end tests (pytest) for every extraction rule, every check, the score and the export.
- A round-trip test: load `reference/seed-super.json`, export it again, and confirm nothing was lost or changed.
- Page tests (Playwright) for: import, open a listing, use a suggestion, save, reload and continue, export.

---

## 14. Build order

### Version 1: get the USVI data finished
- Import JSON (both shapes)
- Read descriptions with plain code (5.2)
- Completeness score and checklist (6)
- Workspaces page and Enrich page with manual editing
- Rooms as spaces, amenities per room
- Autosave, Save, continue where you left off, history
- Activity log
- Export with all checks and the export report
- Tests from section 13
- The light look, without the matrix effect yet

**Version 1 is done when:** I can load my USVI file, fix one villa until it is Ready, export it, and the export passes every check.

### Version 2: more ways in, and photos
- Printed PDF, pasted text, page screenshots (OCR), photo links
- Photo library, photo sorting screen, photo types, permissions
- Map with draggable pin and address lookup
- Duplicates, refreshing a scrape, owner contact list, bulk actions, description cleaning
- Guest preview page
- Bringing back the importer's results
- Matrix effect

### Version 3: calendar and AI
- Calendar and "total for stay" screenshots (8.1, 8.2)
- Optional local AI (Ollama): photo room suggestions, amenity spotting, rewriting descriptions, reading hard screenshots
- Price sanity checks tuned on real data

---

## 15. Open questions for Tony

These do not block Version 1, but the answers change what gets exported.

1. **Two name lists that do not match.** The taxonomy says "eats" and "rides"; the seed 2.0 importer says "dining" and "transportation". The taxonomy resource kinds include lodging, venue and guide; the importer's are building, space and person. Which list wins?
2. **Bus and delivery.** There is no "bus" vehicle class, and nowhere for delivery motorbikes or delivery services. Where should these live?
3. **What the importer saves.** The importer now reads spaces, amenity objects and season fields, but the dispatch step still only sends name, type, capacity and location for resources, skips rooms inside a house ("no resource containment yet"), skips photos linked to resources, and does not carry amenities that sit on resources. When will these be saved?
4. **Photos on a workspace or amenity, and photo types.** Can these be added to the importer?
5. **The en-suite bathroom.** Nested inside the bedroom's own `spaces`, or kept in the building's `spaces` with `parent_id` pointing at the bedroom? And is `parent_id` still needed for spaces that are already nested?
6. **Rule subtype "access"** for the public listing policy: is that the name he wants?
7. **Amenity list.** Should the 88-name amenity list become part of the platform, so the importer checks keys instead of accepting any text?
8. **Opening hours.** Covers (restaurants, bars, cafes) take opening hours from the check-in and check-out times on a rule. Is that right?
9. **Event dates.** Event and admission listings take their dates from the season start and season end on a rule. Is that right?
10. **Price units with no matching frequency.** Per week, per distance, per block, per service and menu-priced have no frequency the importer accepts, so nothing can meet them yet. Should the importer accept them, or should these items be dropped from the checklists? The mapping for the other units is in section 8.3.
11. **Attribute names.** Are `duration`, `service_area`, `cuisine` and the vehicle attribute names (make, model, year, transmission, fuel, min_driver_age) the names you want in the main resource's attributes?
12. **Standard cancellation policy.** Bookable listings with no cancellation policy are exported as drafts, because the importer accepts drafts without one. Does Jouvae want a standard cancellation policy (like the public access policy) that can be added to them, or should each listing get its own?
13. **Policy subtype list.** The importer accepts any policy subtype. The team's known list is cancellation, damage and house_rules; "access" is Jouvae's own. Is that the complete list? Unknown subtypes are flagged as our standard, not refused.
14. **Weekly-only villas and a 5-night stay.** Weekly-only villas are exported as one charge per stay, so the price is for a week. Their minimum stay is 5 nights. How should the platform price a 5-night stay? Options: (a) the full weekly price for any stay up to 7 nights; (b) a price for 5 nights worked out from the weekly rate (the tool does not divide a weekly price into nights, so this needs a rule from you); (c) a 7-night minimum for weekly-only villas. Nothing is calculated until the answer is known.

---

## 16. Reference files

| File | What it is |
|---|---|
| `reference/seed-super.json` | The exact export shape, with a villa, a Jeep rental and a ferry. Tony approved the villa layout |
| `reference/accepted-values.json` | Every value the importer accepts, the 88 amenities with allowed details, and the importer changes still needed |
| `reference/team-vocabulary.json` | The team's own names copied from the platform code: 7 categories, 40 listing types, 8 patterns with their required parts, 14 resource kinds, 41 detail lists (vehicle class, cuisine, activity kind and more) |
| `reference/tony-diagram-villa-ferry.png` | The diagram Tony and I drew: listing, rule, resource, space, amenity, file |
| `reference/style-reference.png` | The look to follow |
| `tests/fixtures/sample-grok-enrichment.json` | Three workspaces from my Grok enrichment file |
| `tests/fixtures/sample-relationships-seed.json` | Three workspaces from my relationships seed file |

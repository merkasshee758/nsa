# Task: "Drop or paste anything" on each listing

**Read this first. These rules apply to everything below.**

- **Do not run any git commands.** No commit, push, branch, merge, rebase, stash or reset. Leave every change uncommitted for Merkasshee to review.
- **Free and local only.** No paid APIs or services. No cloud AI. Any AI is optional, local (Ollama) and runs only on a click. Do not add a dependency that is not in `docs/SPEC.md` section 3 without asking Merkasshee first.
- **Never overwrite Merkasshee's manual edits.** Imports and drops only fill empty fields or create suggestions. Values he typed are never replaced automatically.
- **Use the design system.** Reuse the components in `frontend/src/ui/` and the tokens in `frontend/src/index.css`. No one-off colours, pixel values or palette classes.
- **Do not change the export contract.** Exports must still match `reference/seed-super.json` and pass every check in `reference/accepted-values.json`. Do not edit those reference files to make something pass.
- **Build in small steps and run the tests after each step.** Run `.venv/bin/pytest -m "not slow"` for the back end and `cd frontend && npx tsc -b && npx playwright test` for the pages. Finish and test one part before the next.

Also read `AGENTS.md` and `docs/SPEC.md` before you write any code. `AGENTS.md` lists the hard rules; `docs/SPEC.md` section 3 lists the approved libraries.

---

## A. The goal, in plain words

Each listing gets one box: **"Drop or paste anything."** Merkasshee drops or pastes anything into it: printed PDFs of the whole listing page, phone photos or screenshots, plain text, or text copied from a web page. The tool works out what each piece is and where every value goes on the listing. He does not tag anything. He sees a summary of what was filled, what was updated, and what needs his choice. One button undoes the whole drop.

---

## B. Requirements (exactly these)

### B1. Inputs: any mix, several at once

1. **Printed PDFs of the whole listing page.** Any number of pages. Read the text with `pdfplumber`. If a page has no real text, render that page to an image and read it with OCR.
2. **Any picture:** JPG/JPEG, PNG, WEBP, HEIC/HEIF, GIF, TIFF, BMP. These are screenshots or phone photos of a printed page. Fix the rotation first (use the image's EXIF orientation, then check the text direction). Then read the text with RapidOCR (`rapidocr-onnxruntime`), with Pillow for images and `pillow-heif` for HEIC/HEIF.
3. **Pasted text** with Cmd+V: plain text, and rich text copied from a web page (keep the text; drop the markup).
4. **Pasted screenshot images** from the clipboard (treat them like any picture).
5. No tagging from Merkasshee. The file type decides the source kind.
6. If a picture has almost no text and looks like a property photo, ask Merkasshee in **one click** whether to add it to the listing's photos. Do not add it without his click.
7. **Keep every original file and its extracted text as a source on the listing.** Use the existing `files` and `sources` tables (see "Where things are"). Each source records its kind (`pdf`, `screenshot` or `pasted_text`) and its file name.

### B2. Automatic placement: plain rules and our vocabulary, no AI

Find these, from the extracted text:

- title and description
- guests, bedrooms, beds, bathrooms
- spaces that have beds, and en-suites
- amenities, using our amenity keys, with quantity and details
- check-in and check-out times
- house rules
- cancellation policy
- prices, fees and taxes, stored as **whole cents** (never floats)
- minimum nights
- address, area and locations
- host or manager name

Rules for applying what is found:

- **Empty field:** fill it automatically.
- **Value from the earlier scrape:** update it when the new value is clearly better, and show what changed.
- **Value Merkasshee typed himself:** never replace it automatically. Show a choice with **"Use this"** and **"Keep mine"**.
- Show a summary such as **"Filled 18, updated 4, 2 need your choice, 6 lines not understood"**. Each part of the summary is clickable and opens the list behind it.
- **Nothing is silently dropped.** Every line that is not understood appears in "not understood", with its source file and the line text.
- Every value records its **source kind** (`pdf`, `screenshot` or `pasted_text`) and **the file** it came from.

### B3. Activity log and undo

- Every drop, fill, update and choice is written to the activity log.
- One **"Undo this drop"** button restores the listing exactly as it was before the drop. Use the same undo approach as the existing listing undo (see "Where things are"). Test that undo restores every field, every amenity and every source row.

### B4. Tests

Create fixtures from the St. John sample data. **Use no real guest details** (no names, phone numbers, emails or booking details). Put the fixtures in `tests/fixtures/drop/`:

1. a multi-page printed PDF of the listing page
2. an image-only PDF (pages with no text layer)
3. a tilted JPEG phone photo of a printed page
4. a PNG screenshot
5. a HEIC image
6. plain pasted text
7. rich pasted text (HTML from a web page)

Tests must check:

- each fixture is read
- the fields land in the right places
- Merkasshee's typed values are never replaced
- the photo question appears for the property photo fixture
- undo restores the listing exactly

Fixtures are permanent. Do not generate throwaway test files and delete them. `make test` must pass.

---

## C. Where things are (checked against the code)

### Back end

- **Sources:** table `sources` (first schema in `backend/app/db.py`; `kind` CHECK allows `scrape`, `pdf`, `screenshot`, `pasted_text`, `ai`, `me`, `bulk`). Source writing: `backend/app/store.py` `_record_source`.
- **Field sources:** table `field_sources` (one row per field: table name, row id, field, `source_kind`, `source_id`, time recorded). Read with `store.field_source(conn, table, row_id, name)`. Created in migration 2 (`MIGRATION_2` in `backend/app/db.py`); later migrations rebuilt it, so read the latest version in `db.py`.
- **Edits and manual-edit protection:** `backend/app/store.py`:
  - `insert(...)` (line ~121) creates a row and records its sources.
  - `fill_from_import(...)` (line ~261) writes imported values **only where the field is empty and not edited or approved by hand**. Use this for drop fills.
  - `set_by_hand(...)` (line ~202) writes a value Merkasshee typed and records source `me`.
  - `approve(...)` (line ~248) marks a field as checked by hand.
  - `_check_source_kind` and `SOURCE_KINDS` (line ~29, ~335) list the allowed source kinds. Add the new drop kinds here if they are needed, and in the table CHECK constraints through a new migration.
- **Scoring:** `backend/app/scoring.py` holds the checks (`_check`, `_capacity`, `_roles`, etc.). `store.score_batch` and `store.flush_scores` (lines ~71–100) recompute scores after a write. Call the same path after a drop.
- **Amenities:** table `amenities` (`db.py`, line ~104), linked to `resources`. Editor functions `add_amenity`, `edit_amenity`, `remove_amenity` in `backend/app/editor.py`. The amenity spec is `AMENITY_SPEC` (editor.py line ~23), loaded from `contract.load_accepted()["amenities"]`. Each amenity has a `key` and a `goes_on` list (the resource kinds it may attach to).
- **Spaces (rooms):** table `resources` (`db.py`, line ~84). Room kinds come from `reference/accepted-values.json` key `resource_kinds`. Space subkinds: `editor.SPACE_SUBKINDS`. Room editing: `editor.py` and the `/api/listings/{id}/rooms...` routes in `backend/app/main.py`.
- **Rules (policies, times, house rules, cancellation, prices):** table `rules` (`db.py`, line ~115). Editing routes in `main.py`: `/times`, `/policies`, `/cancellation`, `/price-rules`, `/rules/{rule_id}`.
- **Listing fields:** table `listings` (`db.py`, line ~157).
- **Undo:** `backend/app/editor.py` `_change(...)` (line ~499) records a snapshot of the operations in `history`. `undo_last(conn, listing_id)` (line ~524) reverses the last change; `_undo_op` does one operation. Bulk undo is in `backend/app/bulk.py` (`undo_bulk`). A drop should be one `_change` group so one undo reverses it.
- **Activity log:** table `activity_log` (`db.py`, line ~202). Writers: `bulk._log(conn, message, action)` (bulk.py line ~220), `importer._write_log`, and the editor. Reader: `backend/app/logbook.py` (`page`, `csv_text`), route on the Log page.
- **Photos:** table `files` (`db.py`, line ~144). Routes: `POST /api/listings/{id}/photos` (URLs), `PATCH` and `DELETE` on `/photos/{file_id}`. Editor: `editor.add_photos`.
- **Import of scrape files:** `backend/app/importer.py` (`run_import`, `_import_listing`, `_import_rule`, `_import_resource_amenity`, `_fill`). This is the model for "fill only empty fields".
- **Vocabulary and keys:**
  - `reference/team-vocabulary.json`: the team's names for categories, types and kinds.
  - `reference/accepted-values.json`: allowed values (`listing_category`, `resource_kinds`, `rule_type`, `price_frequency`, `amenities`, and more). Read it through `backend/app/contract.py` (`load_accepted()`).
  - The validator for exports is `backend/app/contract.py` and `backend/app/exporter.py`.
- **Migrations:** `backend/app/db.py`. Each migration is a `MIGRATION_<n>` string and is listed in the `MIGRATIONS` list at the end of the file. The last one is **15**, so **the next migration is `MIGRATION_16`**, added to the list as `(16, MIGRATION_16)`. Never edit an old migration. `SCHEMA_VERSION` is the largest number in the list.
- **Dependencies:** `backend/requirements.txt` lists the packages we install directly. `backend/requirements.lock.txt` holds the exact pinned versions that `make setup` installs (`.venv/bin/pip install -r backend/requirements.lock.txt`). `pdfplumber` is in `docs/SPEC.md` section 3 but **is not installed yet**. `pillow-heif` is **not** in section 3. The exact RapidOCR package is also a choice to confirm. **Ask Merkasshee before adding any of them.** After approval, add the package to `requirements.txt` and update the lock file.

### Front end

- **Listing page:** `frontend/src/pages/ListingPage.tsx` (the page and its save helper), `frontend/src/pages/listingSections.ts` (the eight sections), `frontend/src/pages/ListingDashboard.tsx` (the summary tiles), `frontend/src/types.ts` (types for listing data).
- **Section cards to model on:** `PhotosCard.tsx`, `LocationsCard.tsx`, `PeopleCard.tsx`, `PolicyForm.tsx`, `VillaPanel.tsx` (a "suggestion with an undo" card, a good model for the drop summary), `AmenityFields.tsx`, `RoomFields.tsx`.
- **Shared components:** `frontend/src/ui/index.ts` exports `Button`, `Card`, `PageHeader`, `SidePanel`, `StatCard`, `EmptyState`, `LoadingSkeleton`, `Tag`, `ScoreRing`, `ProgressBar`, `Table`, `Modal`, `Field`, `TextField`, `LongTextField`, `SelectField` and more. Use `Modal` for the "need your choice" list. Use `Tag` for source kinds.
- **Save-as-you-type fields:** `frontend/src/ui/Fields.tsx` (`useAutosave`, `SaveContext`).
- **Tokens:** `frontend/src/index.css` (`@theme` colour, radius and spacing tokens, and the `.dark` overrides). Spacing for `p`, `m` and `gap` is limited to 0, 1, 2, 3, 4, 5, 6, 8 and 12; `tests/frontend/test_tokens.py` enforces this and forbids palette classes and arbitrary values.
- **API client:** `frontend/src/api.ts`.

### Tests

- **Back end:** `tests/backend/test_*.py` (pytest; `pytest.ini` puts `backend` on the path). Tests use their own databases in temporary folders: set `NSA_DB_PATH` with `monkeypatch`. Existing examples: `test_import.py`, `test_editor.py`, `test_bulk.py`, `test_locations_save.py`, `test_migrations.py`.
- **Fixtures:** `tests/fixtures/*.json` (the existing ones include `villas-sample.json`, `scoring-cases.json`, `contract-problems.json`). New drop fixtures go in `tests/fixtures/drop/`.
- **Token checks:** `tests/frontend/test_tokens.py`.
- **Page tests:** `frontend/tests/pages/*.spec.ts` (Playwright). `helpers.ts` has the import helpers. `playwright.config.ts` starts the back end on port 8011 and the front end on 5174 (fake map token) and 5175 (no map token). Tests must never call Mapbox or Nominatim: use the fake token and mocks, as `map-helpers.ts` does.
- **Run everything:** `make test` (backend `-m "not slow"`, then the page tests).

---

## D. Definition of done

- [ ] Asked Merkasshee before adding `pdfplumber`, `pillow-heif` and the RapidOCR package, and got his answer. *Not done:* Not confirmed in this session. OpenCode added the three libraries; ask before relying on this.
- [ ] Each input type in B1 is read: multi-page PDF, image-only PDF, tilted JPEG, PNG, HEIC, plain paste, rich paste. *Not done:* A multi-page PDF is not tested yet.
- [x] Originals and extracted text are kept as sources on the listing with their kind and file.
- [ ] Each field in B2 lands in the right place from the fixtures. *Not done:* Bedrooms, beds and bathrooms have no place in the team's list yet, so they are listed as not understood.
- [ ] Empty fields are filled; scrape values are updated only when clearly better, and the change is shown. *Not done:* The update path (a scrape value replaced by a clearly better one) has no test yet.
- [x] Merkasshee's typed values are never replaced; "Use this" and "Keep mine" appear for them.
- [x] The summary shows filled, updated, need-choice and not-understood counts, and each part is clickable. Nothing is dropped silently.
- [x] Every value records its source kind and file.
- [x] Every drop, fill, update and choice is in the activity log.
- [x] "Undo this drop" restores the listing exactly (fields, amenities, rooms, sources), and the test proves it.
- [x] The property-photo question appears for the photo fixture, and nothing is added without the click.
- [ ] Fixtures in `tests/fixtures/drop/` contain no real guest details. *Not done:* Not audited for the older fixtures. The new description fixture is invented.
- [x] New migration is `MIGRATION_16` and is listed in `MIGRATIONS`. No old migration was edited.
- [x] No palette classes, arbitrary values or one-off styling. `tests/frontend/test_tokens.py` passes.
- [ ] Export still matches `reference/seed-super.json` and passes `reference/accepted-values.json`. The round-trip test passes. *Not done:* The round-trip test passes. The accepted-values check shows two notes that were already in the sample before the drop; the drop adds none.
- [x] `make test` passes with no failures.
- [x] Any AI feature is optional and off by default. The app works fully without it.
- [x] No git commands were run.
- [x] `docs/tasks/drop-anything-REPORT.md` is written (see F).

---

## E. Steps, in order

1. Ask Merkasshee about the three libraries (section C, Dependencies). Wait for the answer.
2. Add the migration for the drop tables and any new source kinds. Test migrations.
3. Build the readers: PDF text, image rotation and OCR, clipboard text. One at a time, each with its fixtures and tests.
4. Build the placement rules and the summary, using the existing store functions (`fill_from_import`, `set_by_hand`).
5. Build the "need your choice" list and the one-click photo question.
6. Build the activity log entries and "Undo this drop" as one change group.
7. Build the front end box and summary on the listing page, using the design system.
8. Run `make test` and fix every failure.

---

## F. Required report

When finished, write `docs/tasks/drop-anything-REPORT.md` in plain English:

1. What was built, in short paragraphs.
2. Test results: the exact `make test` summary lines.
3. Anything not done, and why.
4. Decisions made (for example, how a line is matched to a field), with the reason for each.
5. The list of changed and new files.
6. A note on how Merkasshee can check the feature by hand (which listing to drop what on).

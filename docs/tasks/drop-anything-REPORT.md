# Report: "Drop or paste anything" on each listing

## What was built

On each listing there is now a box, "Drop or paste anything". You can drop a file, choose a file, or paste text. The tool reads it and:

- **Fills** empty fields on the listing (check-in and check-out times, the nightly price, minimum nights, the address, the host name, the title and description, amenities it recognises, and bedroom spaces).
- **Asks you** when a value differs from one you typed yourself. You see "Keep mine" and "Use this" for each one. Your typed values are never replaced automatically.
- **Lists what it could not place** under "Not understood", with the file and the line.
- **Keeps the original file** on the listing, tagged as a PDF, screenshot or pasted text.
- **Asks one question** when a picture looks like a property photo: "Yes, add it to the photos" or "No, not a photo". Nothing is added without your click.
- **Undoes the whole drop** with one button, "Undo this drop". This puts back the listing's data exactly as it was.

The summary has four counts (Filled, Updated, Need your choice, Not understood). Click any count to open its list.

No AI is used. All of this runs with plain rules on this Mac.

## Test results

- **Back end (`pytest -m "not slow"`):** 383 passed, 1 slow test skipped by design.
- **Round-trip test:** passes.
- **Page tests (Playwright):** 122 passed. The drop box has 8 page tests of its own: a PDF and a JPEG together, pasted text, Keep mine, Use this, the photo question (Yes and No), undo, a broken file, and Not understood.
- **Type check:** passes.
- **`make test`:** passed on the final code. One earlier run failed on a map drag test that passed when run alone. It looks like a timing flake in that test. I did not fix it.
- **Mac app:** `make dmg` built the app and installer. I installed it into /Applications, opened it, and dropped the printed PDF on Villa Kalorama in the St. John Ultimate Villas workspace. The summary showed, and Undo restored the listing exactly.

Tests added or changed:

- `tests/backend/test_drop_apply.py` (9 tests): filling, hand-typed values, choices, undo, export, bad names.
- `tests/backend/test_drop_api.py` (8 tests): the drop, undo, choice and photo routes over HTTP, including a broken file.
- `tests/backend/test_drop_export.py` (3 tests): drop files never reach the export; a drop adds no new accepted-value notes and clears the "importer will refuse" on the price.
- `tests/backend/test_drop_place.py`: description line, space labels, team amenity keys.
- `frontend/tests/pages/drop.spec.ts` (8 tests): the drop box in the browser.

## Problems found and fixed on the way

- **Unsafe choice names:** the choice route built database queries from table and field names sent by the browser. It now checks them against the store's rules and refuses anything else.
- **Wrong amenity keys:** Wi-Fi was saved as `wireless_internet`. The team's key is `wi_fi`. The aliases now use only the team's keys.
- **Made-up attributes:** bedrooms, beds and bathrooms were saved as room attributes the team's list does not have. They are no longer saved that way.
- **Hidden read errors:** a broken file gave a raw server error. It now gives a plain message ("could not read 'broken.pdf'") and is logged.
- **Price shown as cents:** the summary showed `55000`. It now shows `$550.00`.
- **Duplicate space labels:** "Space: Bedroom 1: Bedroom 1" is now "Space: Bedroom 1".
- **Description rule:** added. A line that starts "Description:" is now placed on the listing.
- **Button wording:** "Use theirs" is now "Use this", as the spec says.

## Not done, or not working

1. **Quitting the Mac app hangs, and the server can stay running.** This is the most important open problem.
   - Quit is blocked by a hidden modal message from the launcher. I could not read its text, because it doesn't show in the window list or in a screenshot.
   - I changed the launcher so it records and stops the real Python server, not the shell that started it. The stop command works when run by hand: it stops the server and frees port 8000.
   - I did not get the quit itself to complete. Each time, I had to force-close the app and stop the server by hand.
   - Next step: open `scripts/NSA-Task-Force.applescript` in Script Editor, run the quit, and read the dialog. Its text will show which branch is failing.
2. **Bedrooms, beds and bathrooms are not placed.** The team's list has no field for them yet. They are listed as "Not understood" with that reason. Someone needs to decide where they belong.
3. **Multi-page PDFs are not tested.** Every fixture is a single page.
4. **The update path is not tested.** The rule "replace a scrape value when the new one is clearly better" has no test yet.
5. **Dropped photos have no web address.** A picture added with "Yes" appears in the listing's photos, but it stays out of the export until it has an https link. The export format requires one.
6. **Check-in and check-out show as choices on Villa Kalorama.** Its check-in value was cleared by hand, so the rule asks rather than overwrites. The choice shows "(null)" where it should say "empty". Not fixed.
7. **Accepted-values check is not clean on the sample.** The sample already has two notes before any drop: no visible-to-guests policy, and no cancellation policy. The drop adds none.
8. **Leftovers from the test drop on the real database:** the uploaded printed PDF stays in `uploads/drops`. The drop record stays in the database marked as undone. The undo restores the listing's data; I did not check that the source rows are removed.
9. **Fixtures not audited.** The older drop fixtures (`printed.pdf`, the pictures) were not checked for real guest details. The new description fixture is invented.
10. **Export check is not clean for the whole workspace.** The round-trip test passes. The accepted-values check shows the two sample notes above. Nothing else.

## Decisions I made

- Bedrooms, beds and bathrooms are listed as "Not understood", not saved in a made-up field. This follows the team-names rule.
- "Yes, add it to the photos" links the file to the listing as a local photo, and keeps it out of the export until it has a web address. Undo removes the link too.
- Undo covers the photo answer as well as the drop, because the answer is written into the drop's own history entry.
- The description rule catches lines starting "Description:", "About:" or "Summary:".

## Changed files

Built or changed for this job (uncommitted; no git commands were run):

- Back end: `backend/app/drop_place.py`, `backend/app/drop_apply.py`, `backend/app/main.py`, plus the earlier drop work in `backend/app/drops.py`, `backend/app/db.py`, `backend/app/store.py`, `backend/app/rebuild.py`, `backend/app/editor.py`, `backend/requirements.txt`, `backend/requirements.lock.txt`.
- Front end: `frontend/src/pages/ListingPage.tsx`, `frontend/src/api.ts`.
- Mac app: `scripts/NSA-Task-Force.applescript`.
- Tests: `tests/backend/test_drop_apply.py`, `tests/backend/test_drop_api.py`, `tests/backend/test_drop_export.py`, `tests/backend/test_drop_place.py`, `tests/backend/test_drops_read.py`, `frontend/tests/pages/drop.spec.ts`.
- Fixtures: `tests/fixtures/drop/pasted-description.txt`, `tests/fixtures/drop/property-photo.jpg`.
- Task files: `docs/tasks/drop-anything.md` (checklist ticked), `docs/tasks/drop-anything-REPORT.md` (this file).

## How to check

1. In the project folder, run `make test`. Expect no failures.
2. Open the app from /Applications. Open Villa Kalorama, then drop `tests/fixtures/drop/printed.pdf` into the box. The summary shows the counts. Click "Filled" to see the list.
3. Click "Undo this drop". The summary goes away and the listing is back as it was.
4. Quit the app. Check that port 8000 is free (`lsof -nP -iTCP:8000 -sTCP:LISTEN`). This check currently fails; see problem 1.

# NSA Task Force

My own listing enricher for Jouvae. Load a scrape file, see how complete every listing is, fill the gaps from printed pages, screenshots, pasted text and photo links, then export listings in the exact shape the Jouvae importer accepts.

Just for me, runs on my own machine, and everything it uses is free.

## Start here

- **What to build:** `docs/SPEC.md`
- **Rules for coding agents:** `AGENTS.md`
- **The export shape:** `reference/seed-super.json`
- **What the importer accepts:** `reference/accepted-values.json`
- **The team's names for everything:** `reference/team-vocabulary.json`
- **The look:** `reference/style-reference.png`
- **Sample data for tests:** `tests/fixtures/`

## Build order

1. **Version 1:** import JSON, read descriptions, completeness score, edit, save and resume, activity log, export with checks
2. **Version 2:** printed PDFs, pasted text, screenshots, photo links, photo sorting, map, duplicates, guest preview
3. **Version 3:** calendar screenshots and optional local AI

## Stack

Python (FastAPI) and SQLite for the back end, React (Vite, TypeScript, Tailwind) for the front end. All free and open source.

## The Mac app

You can open the app from the Dock, with no Terminal. It runs this project from `~/Mango/nsa`, so it only works on this Mac with the project folder in place. Python is not bundled inside the app.

**Where your data lives**

- `~/Library/Application Support/NSA Task Force/nsa.sqlite`: your listings and everything in them
- `~/Library/Application Support/NSA Task Force/backups/`: a copy of the database, made each time the app starts. The newest 10 are kept; older ones are deleted.
- `~/Library/Application Support/NSA Task Force/logs/app.log`: what the app did, and any start-up errors
- `~/Documents/NSA Task Force`: a shortcut (alias) that opens the folder above
- `~/Documents/NSA Task Force (old copy)`: the old copy from before the move. It is kept until you have checked everything and deleted it yourself.

**Build and install**

- `make dmg`: rebuilds the website, the Mac app and the installer. The installer is `build/NSA-Task-Force.dmg`. Open it and drag the app to Applications.
- `make build`: rebuilds only the website, for changes to the screens. The app serves the rebuilt files straight away: quit it and open it again.
- `make mac-app`: rebuilds only the app icon and the app.
- `make test`: runs all the checks (backend and page tests). Run it before you rely on a change.

After you change code, `make dmg` is all you need. Then reinstall from the DMG, or just quit and reopen the app if you only changed the screens.

**Restore from a backup**

1. Quit NSA Task Force (use Quit from the Dock or the menu bar).
2. In `~/Library/Application Support/NSA Task Force/`, rename `nsa.sqlite` to `nsa-before-restore.sqlite`. This keeps what you have now.
3. Copy the backup you want from `backups/` into that folder and name it `nsa.sqlite`.
4. Open NSA Task Force. The app makes a fresh backup before it starts.

**If the app won't open**

Open `~/Library/Application Support/NSA Task Force/logs/app.log`. The last lines say what went wrong. If it says the backup failed, the app did not start on purpose, so your data is safe.

**Logo**

The emblem is `reference/brand/nsa-emblem.png` (the unchanged logo). The app icon, the installer icon and the browser-tab icons all use `reference/brand/nsa-icon-master-1024.png`, made by `scripts/make-icon-master.py`. Do not change the emblem file itself.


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

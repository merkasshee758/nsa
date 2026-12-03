# Instructions for coding agents

This repo is **NSA Task Force**, Merkasshee's personal listing enricher for Jouvae. Read `docs/SPEC.md` before writing any code.

## Hard rules

1. **Never commit, push, merge, rebase or create branches.** Merkasshee does all git work himself. Leave every change uncommitted for him to review. If a task seems to need a commit, stop and tell him.
2. **Everything must be free.** Only free and open-source libraries and services. No paid APIs, no services that need a paid key. Ask before adding any dependency that is not listed in `docs/SPEC.md` section 3. **Exception (approved by Merkasshee):** Mapbox GL JS for the maps, using his own public token from `.env` as `VITE_MAPBOX_TOKEN`. Mapbox is used for map display and draggable pins only, never for geocoding or for storing coordinates. Address lookup stays on Nominatim.
3. **AI is optional and local.** The app must work fully with AI switched off. Any AI feature uses a free local model (Ollama) and runs only when the user clicks for it.
4. **The export contract is fixed.** Exports must match `reference/seed-super.json` and pass every check in `reference/accepted-values.json`. Do not change the reference files to make an export pass. Change the code.
5. **Use the team's names.** Take category, type, kind, subkind and detail values from `reference/team-vocabulary.json` and `reference/accepted-values.json`. Do not invent new ones.
6. **Prices are whole numbers in cents.** Never store or compare money as floats.
7. **Never overwrite something the user edited by hand.** Imports and suggestions only fill empty fields or create suggestions.
8. **Log every change and every error** to the activity log (SPEC section 12).
9. **No secrets in code.** Settings that are private go in `.env`, which is in `.gitignore`.
10. **Work brick by brick.** Build in the order of SPEC section 14. Finish and test one piece before starting the next. Do not build Version 2 or 3 features while Version 1 is unfinished.
11. **Tests stay permanent.** Add to the fixtures in `tests/fixtures/`. Never generate throwaway test files and delete them.
12. **Explain in plain English.** When reporting back, say what changed and how to check it, without jargon.

## How to check your work

- Run the back-end tests (`pytest`) and the page tests (Playwright) before saying a task is done.
- Run the round-trip test: load `reference/seed-super.json`, export it, and confirm nothing changed.
- Say clearly what you did not finish or could not test.

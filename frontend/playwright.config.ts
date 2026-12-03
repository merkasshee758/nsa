import { defineConfig } from "@playwright/test";

// The page tests start their own back end (with a fresh, separate database) and their own front end,
// on ports 8011 and 5174, so they never touch the database or servers used by `make dev`.
export default defineConfig({
  testDir: "tests/pages",
  workers: 1,
  use: { baseURL: "http://127.0.0.1:5174" },
  webServer: [
    {
      command:
        "mkdir -p ../test-results && rm -f ../test-results/page-test.sqlite && rm -rf ../test-results/exports && " +
        "NSA_DB_PATH=../test-results/page-test.sqlite NSA_EXPORTS_DIR=../test-results/exports " +
        "../.venv/bin/uvicorn app.main:app " +
        "--app-dir ../backend --host 127.0.0.1 --port 8011",
      url: "http://127.0.0.1:8011/api/health",
      reuseExistingServer: false,
    },
    {
      // A fake token: the tests never reach Mapbox (see tests/pages/map.spec.ts, which stops those requests).
      command: "VITE_MAPBOX_TOKEN=pk.test-fake-token NSA_API_PORT=8011 npm run dev -- --host 127.0.0.1 --port 5174 --strictPort",
      url: "http://127.0.0.1:5174",
      reuseExistingServer: false,
    },
    {
      // The same front end with no map token, to check the message shown instead of the map.
      command: "VITE_MAPBOX_TOKEN= NSA_VITE_CACHE=node_modules/.vite-no-token NSA_API_PORT=8011 npm run dev -- --host 127.0.0.1 --port 5175 --strictPort",
      url: "http://127.0.0.1:5175",
      reuseExistingServer: false,
    },
  ],
});

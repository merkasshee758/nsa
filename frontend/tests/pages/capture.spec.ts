import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import path from "node:path";
import { stopMapbox } from "./map-helpers";
import { fullScreenshot } from "./helpers";

// Saves screenshots of the listing screens at 1440 px to reference/screens/, from the test database only.
const API = "http://127.0.0.1:8011";
const FIXTURE = "../tests/fixtures/villas-sample.json";
const OUT = path.resolve(process.cwd(), "../reference/screens");

test.use({ viewport: { width: 1440, height: 900 } });

async function bayHouse(request: APIRequestContext): Promise<number> {
  const started = await request.post(`${API}/api/imports`, { data: { path: FIXTURE } });
  expect(started.ok()).toBeTruthy();
  const { import_id } = (await started.json()) as { import_id: number };
  let state = "running";
  for (let attempt = 0; attempt < 240 && (state === "running" || state === "queued"); attempt++) {
    state = ((await (await request.get(`${API}/api/imports/${import_id}`)).json()) as { state: string }).state;
    if ((state === "running" || state === "queued")) await new Promise((done) => setTimeout(done, 250));
  }
  const workspaces = (await (await request.get(`${API}/api/imports/${import_id}/workspaces`)).json()) as {
    name: string;
    listings: { id: number; name: string }[];
  }[];
  const workspace = workspaces.find((w) => w.name === "Ultimate villas sample")!;
  return workspace.listings.find((l) => l.name === "Bay House")!.id;
}

async function shot(page: Page, id: number, section: string, file: string) {
  await page.goto(`/#/listing/${id}/${section}`);
  await expect(page.getByRole("button", { name: "Back", exact: true })).toBeVisible();
  await page.waitForTimeout(400);
  await fullScreenshot(page, path.join(OUT, file));
}

test("save the listing screens at 1440 px", async ({ page, request }) => {
  const id = await bayHouse(request);
  await shot(page, id, "rooms", "spaces-1440.png");
  await shot(page, id, "pricing", "calendar-nothing-selected-1440.png");
  await page.goto(`/#/listing/${id}`);
  await expect(page.getByRole("img", { name: /^Score / })).toBeVisible();
  await page.waitForTimeout(400);
  await fullScreenshot(page, path.join(OUT, "dashboard-1440.png"));
});

// The three panel states of the calendar, and the cancellation policy panel, from the Airbnb-style screens.
test("save the calendar panel states at 1440 px", async ({ page, request }) => {
  const id = await bayHouse(request);
  await page.goto(`/#/listing/${id}/pricing`);
  await expect(page.getByTestId("calendar")).toBeVisible();
  await page.waitForTimeout(300);
  await fullScreenshot(page, path.join(OUT, "calendar-nothing-selected-1440.png"));

  const days = await page.locator("[data-day]").evaluateAll((els) => els.map((e) => e.getAttribute("data-day")!));
  await page.locator(`[data-day="${days[10]}"]`).click();
  await page.locator(`[data-day="${days[13]}"]`).click({ modifiers: ["Shift"] });
  await expect(page.getByTestId("selection-pill")).toBeVisible();
  await page.waitForTimeout(300);
  await fullScreenshot(page, path.join(OUT, "calendar-dates-selected-1440.png"));

  await page.getByRole("button", { name: "Custom settings" }).click();
  await expect(page.getByRole("button", { name: "Done" })).toBeVisible();
  await page.waitForTimeout(300);
  await fullScreenshot(page, path.join(OUT, "calendar-custom-settings-1440.png"));

  await page.getByRole("button", { name: /^Cancellation policy/ }).click();
  await expect(page.getByRole("heading", { name: "Cancellation policy", exact: true })).toBeVisible();
  await page.waitForTimeout(300);
  await fullScreenshot(page, path.join(OUT, "cancellation-policy-1440.png"));
});

// The restyled pages, one screenshot each at 1440 px, with the sidebar.
test("save the restyled pages at 1440 px", async ({ page, request }) => {
  await bayHouse(request);
  const pages: [string, string, string][] = [
    ["#/", "workspaces", "workspaces-1440.png"],
    ["#/import", "h2", "import-1440.png"],
    ["#/prices", "price-check-page", "price-check-1440.png"],
    ["#/log", "tbody tr", "activity-log-1440.png"],
    ["#/settings", "h2", "settings-1440.png"],
    ["#/style-guide", "style-guide", "style-guide-1440.png"],
  ];
  for (const [hash, ready, file] of pages) {
    await page.goto(`/${hash}`);
    if (ready === "workspaces") await expect(page.getByRole("heading", { name: "Workspaces", exact: true })).toBeVisible();
    else if (ready === "price-check-page") await expect(page.getByTestId("price-check-page")).toBeVisible();
    else if (ready === "style-guide") await expect(page.getByTestId("style-guide")).toBeVisible();
    else if (ready === "tbody tr") await expect(page.locator("tbody tr").first()).toBeVisible();
    else await expect(page.getByRole("heading", { name: hash === "#/import" ? "Import a file" : "Settings", exact: true })).toBeVisible();
    await page.waitForTimeout(400);
    await fullScreenshot(page, path.join(OUT, file));
  }
});

// The dashboard at the sizes and zooms the review asks for. A zoom is a density setting (deviceScaleFactor);
// the last one is also the width a real 150% browser zoom gives a 1440 px screen (960 CSS px).
const DASHBOARD_SHOTS = [
  { file: "dashboard-1440x900.png", width: 1440, height: 900, scale: 1 },
  { file: "dashboard-1280x800.png", width: 1280, height: 800, scale: 1 },
  { file: "dashboard-1440x900-zoom90.png", width: 1440, height: 900, scale: 0.9 },
  { file: "dashboard-1440x900-zoom125.png", width: 1440, height: 900, scale: 1.25 },
  { file: "dashboard-1440x900-zoom150.png", width: 1440, height: 900, scale: 1.5 },
  { file: "dashboard-960x600-zoom150.png", width: 960, height: 600, scale: 1.5 },
];

test("save the dashboard at each size and zoom", async ({ browser, request }) => {
  const id = await bayHouse(request);
  const baseURL = test.info().project.use.baseURL;
  for (const shot of DASHBOARD_SHOTS) {
    const context = await browser.newContext({
      baseURL,
      viewport: { width: shot.width, height: shot.height },
      deviceScaleFactor: shot.scale,
    });
    const page = await context.newPage();
    await page.goto(`/#/listing/${id}`);
    await expect(page.getByTestId("tile-pricing")).toBeVisible();
    await page.waitForTimeout(400);
    await page.screenshot({ path: path.join(OUT, shot.file), fullPage: false });
    await context.close();
  }
});

// The Locations screen with a pin selected, in light and dark, for the review. The map is the blank stand-in
// style here, so the pins, legend and panel are what is being checked.
test("save the locations screen in light and dark at 1440 px", async ({ page, request }) => {
  const id = await bayHouse(request);
  await stopMapbox(page.context());
  await page.goto(`/#/listing/${id}/locations`);
  await expect(page.getByRole("button", { name: "Back", exact: true })).toBeVisible();
  await page.getByRole("list", { name: "Pins" }).getByRole("button", { name: /Headquarters/ }).click();
  await page.waitForTimeout(400);
  await fullScreenshot(page, path.join(OUT, "locations-1440.png"));
  await page.getByRole("button", { name: "Dark mode" }).click();
  await page.waitForTimeout(400);
  await fullScreenshot(page, path.join(OUT, "locations-dark-1440.png"));
});

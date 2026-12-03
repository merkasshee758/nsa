import { expect, type APIRequestContext, type Page } from "@playwright/test";

export type Section = "basics" | "photos" | "pricing" | "availability" | "rooms" | "locations" | "policies" | "people";

// The workspace page's listing cards are links whose names include the whole card, so find one by its name.
export async function openCard(page: Page, name: string): Promise<void> {
  await page
    .locator('a[data-testid="listing-card"]')
    .filter({ has: page.getByText(name, { exact: true }) })
    .click();
  await expect(page.getByRole("heading", { name, exact: true })).toBeVisible();
}

// The dashboard address of the listing the page is on.
function dashboardUrl(page: Page): string {
  return page.url().replace(/\/(basics|photos|pricing|availability|rooms|locations|policies|people)\/?$/, "");
}

export async function openDashboard(page: Page): Promise<void> {
  await page.goto(dashboardUrl(page));
  await expect(page.getByTestId("tile-basics")).toBeVisible();
}

// Opens one section full screen, for example Pricing.
export async function openSection(page: Page, section: Section): Promise<void> {
  await page.goto(`${dashboardUrl(page)}/${section}`);
  await expect(page.getByRole("button", { name: "Back", exact: true })).toBeVisible();
}

// Opens a closed-by-default box on the dashboard, without closing it if it is already open.
// A long list opens in a pop-up window from the row that names it. Open the row's button, and wait for the window.
async function openPopup(page: Page, title: string, testId: string) {
  // A window left open from an earlier step would cover the page, so close it first.
  if ((await page.locator("dialog[open]").count()) > 0) {
    await page.keyboard.press("Escape");
    await expect(page.locator("dialog[open]")).toHaveCount(0);
  }
  const row = page.getByText(title, { exact: true }).locator("xpath=../..");
  await row.getByRole("button", { name: "Open", exact: true }).click();
  const popup = page.getByTestId(testId);
  await expect(popup).toBeVisible();
  return popup;
}

// The Missing items list opens in a pop-up window from the dashboard. Open it and return the list items.
export async function openMissing(page: Page) {
  await openDashboard(page);
  const popup = await openPopup(page, "What is still missing, and how the score works", "missing-popup");
  return popup.locator("ul > li");
}

// Undo the newest change from the dashboard's History pop-up window.
export async function undoLast(page: Page): Promise<void> {
  await openDashboard(page);
  const popup = await openPopup(page, "History", "history-popup");
  await popup.getByRole("button", { name: "Undo last change", exact: true }).click();
}

// The Calendar and pricing screen has rows that open when clicked. Open one, unless it is already open.
export async function openSettingsRow(page: Page, title: string): Promise<void> {
  const row = page.getByRole("button", { name: new RegExp(`^${title}`) });
  if ((await row.getAttribute("aria-expanded")) !== "true") await row.click();
}

// Types the default price and leaves the box, which saves it.
export async function setDefaultPrice(page: Page, amount: string): Promise<void> {
  const field = page.getByLabel(/Default price in dollars/);
  await field.fill(amount);
  await field.press("Tab");
}

// Imports the locations sample into its own workspace and opens one listing's Locations section.
export async function openLocationsSample(page: Page, request: APIRequestContext, listingName: string): Promise<void> {
  const API = "http://127.0.0.1:8011";
  const started = await request.post(`${API}/api/imports`, { data: { path: "../tests/fixtures/locations-sample.json" } });
  const { import_id } = (await started.json()) as { import_id: number };
  for (let attempt = 0; attempt < 240; attempt++) {
    const state = ((await (await request.get(`${API}/api/imports/${import_id}`)).json()) as { state: string }).state;
    if (state !== "running" && state !== "queued") break;
    await new Promise((done) => setTimeout(done, 250));
  }
  const workspaces = (await (await request.get(`${API}/api/imports/${import_id}/workspaces`)).json()) as {
    id: number;
    name: string;
  }[];
  const workspace = workspaces.find((w) => w.name === "Locations sample")!;
  await page.goto(`/#/workspace/${workspace.id}`);
  await openCard(page, listingName);
  await openSection(page, "locations");
}

// A screenshot of the whole page. Only the main column scrolls, so the window is made tall enough to show all of it.
export async function fullScreenshot(page: Page, file: string): Promise<void> {
  const needed = await page.evaluate(() => {
    const main = document.querySelector("main");
    return main ? Math.ceil(main.getBoundingClientRect().top + main.scrollHeight) : window.innerHeight;
  });
  const size = page.viewportSize()!;
  if (needed > size.height) await page.setViewportSize({ width: size.width, height: needed });
  await page.screenshot({ path: file });
}

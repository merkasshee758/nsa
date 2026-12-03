import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import { openSettingsRow } from "./helpers";

// The plain-words screens: spaces, pricing, and availability with the calendar.
// Each test imports its own copy of the sample workspace (tests/fixtures/villas-sample.json).
const API = "http://127.0.0.1:8011";
const FIXTURE = "../tests/fixtures/villas-sample.json";

async function importVillas(request: APIRequestContext): Promise<{ id: number; listings: { id: number; name: string }[] }> {
  const started = await request.post(`${API}/api/imports`, { data: { path: FIXTURE } });
  expect(started.ok()).toBeTruthy();
  const { import_id } = (await started.json()) as { import_id: number };
  let state = "running";
  for (let attempt = 0; attempt < 240 && (state === "running" || state === "queued"); attempt++) {
    state = ((await (await request.get(`${API}/api/imports/${import_id}`)).json()) as { state: string }).state;
    if ((state === "running" || state === "queued")) await new Promise((done) => setTimeout(done, 250));
  }
  expect(state).toBe("done");
  const workspaces = (await (await request.get(`${API}/api/imports/${import_id}/workspaces`)).json()) as {
    id: number;
    name: string;
    listings: { id: number; name: string }[];
  }[];
  return workspaces.find((w) => w.name === "Ultimate villas sample")!;
}

async function openListing(page: Page, request: APIRequestContext, name: string, section: string) {
  const workspace = await importVillas(request);
  const listing = workspace.listings.find((l) => l.name === name)!;
  await page.goto(`/#/listing/${listing.id}/${section}`);
  return listing;
}

// The box that adds a space at the top of the Spaces card (not the ones inside a space).
const topAdder = (page: Page) =>
  page.getByTestId("space-adder").filter({ has: page.getByRole("button", { name: "Add a space", exact: true }) });

test("a space has a type that fills in its name, and the add button is always visible", async ({ page, request }) => {
  await openListing(page, request, "Bay House", "rooms");
  const adder = topAdder(page);
  await expect(adder.getByRole("button", { name: "Add a space", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Add a space inside this one" }).first()).toBeVisible();

  await adder.getByLabel(/^Type/).selectOption("pool");
  await expect(adder.getByLabel("Name", { exact: true })).toHaveValue("Pool");
  await adder.getByLabel("Name", { exact: true }).fill("Hot pool");
  await adder.getByRole("button", { name: "Add a space", exact: true }).click();
  await expect(page.locator('[data-room="Hot pool"]')).toBeVisible();
});

test("a space inside another space, for an en-suite, is added under it", async ({ page, request }) => {
  await openListing(page, request, "Bay House", "rooms");
  const bedroom = page.locator('[data-room="Bedroom 1"]');
  const inside = bedroom.getByTestId("space-adder");
  await inside.getByLabel(/^Type/).selectOption("bathroom");
  await inside.getByRole("button", { name: "Add a space inside this one" }).click();
  await expect(bedroom.locator('[data-room="Bathroom"]')).toBeVisible();
});

test("the calendar and pricing screen shows the settings in plain words, with weekly, season, weekend and fee lines", async ({ page, request }) => {
  await openListing(page, request, "Bay House", "pricing");
  await expect(page.getByTestId("calendar")).toBeVisible();

  await openSettingsRow(page, "Price details");
  await page.getByLabel(/Default price in dollars/).fill("300");
  await page.getByLabel(/Default price in dollars/).press("Tab");
  await expect(page.getByText("Saved at")).toBeVisible();
  await page.getByLabel("Weekend price in dollars").fill("400");
  await page.getByRole("button", { name: "Save weekend price" }).click();
  await page.getByLabel("Add a weekly rate, in dollars for 7 nights").fill("8960");
  await page.getByRole("button", { name: "Add this weekly rate" }).click();
  await expect(page.getByTestId("weekly-line")).toHaveText("$8,960 per week (7 nights)");

  await openSettingsRow(page, "Seasons");
  const season = page.getByTestId("add-season");
  await season.getByLabel("Season name").fill("Summer");
  await season.getByLabel("Fixed price in dollars").fill("480");
  await season.getByLabel("First day").fill("2027-06-01");
  await season.getByLabel("Last day").fill("2027-08-31");
  await season.getByLabel("Minimum nights").fill("3");
  await season.getByRole("button", { name: "Add this season" }).click();
  await expect(page.getByRole("textbox", { name: "Season name" }).first()).toHaveValue("Summer");

  await openSettingsRow(page, "Extra fees");
  const fee = page.getByTestId("add-fee");
  await fee.getByLabel("Fee name").fill("Late arrival");
  await fee.getByLabel("Price in dollars").fill("75");
  await fee.getByLabel("Charged when").fill("A guest arrives after 10 PM");
  await fee.getByRole("button", { name: "Add this fee" }).click();
  await expect(page.getByTestId("fee-row").last().getByLabel("Charged when")).toHaveValue("A guest arrives after 10 PM");
  await expect(page.getByTestId("fee-row").last().getByText("This listing only")).toBeVisible();

  const shown = await page.getByTestId("calendar-pricing").innerText();
  expect(shown).not.toMatch(/\bflat\b|\bfrequency\b|\bvalue\b|\brule\b/i);
});

test("a season with no dates says so, and a day can be priced, blocked and opened on the calendar", async ({ page, request }) => {
  const listing = await openListing(page, request, "Bay House", "pricing");
  // A season with no dates yet, added through the same route the screen uses.
  await request.post(`${API}/api/listings/${listing.id}/price-rules`, { data: { name: "Spring", amount: "300", frequency: "per_night", scope: "season" } });
  await page.goto(`/#/listing/${listing.id}/pricing`);
  await openSettingsRow(page, "Seasons");
  await expect(page.getByText("These seasons have no dates yet")).toBeVisible();

  await openSettingsRow(page, "Availability settings");
  await page.getByLabel("Guests in Bay House").fill("8");
  await page.getByLabel("Guests in Bay House").press("Tab");
  await page.getByLabel("Check-in time").fill("16:00");
  await page.getByLabel("Check-in time").press("Tab");
  await page.waitForTimeout(1500);
  await page.reload();
  await openSettingsRow(page, "Availability settings");
  await expect(page.getByLabel("Guests in Bay House")).toHaveValue("8");
  await expect(page.getByLabel("Check-in time")).toHaveValue("16:00");

  // Choose two days by dragging, then set a price for them.
  const days = await page.locator("[data-day]").evaluateAll((els) => els.map((e) => e.getAttribute("data-day")!));
  await page.locator(`[data-day="${days[3]}"]`).hover();
  await page.mouse.down();
  await page.locator(`[data-day="${days[4]}"]`).hover();
  await page.mouse.up();
  await expect(page.getByTestId("selection-pill")).toBeVisible();
  await page.getByLabel("Price per night for these dates").fill("350");
  await page.getByLabel("Price per night for these dates").press("Tab");
  await expect(page.locator(`[data-day="${days[3]}"]`)).toContainText("$350");

  // Block one day, then open it again.
  await page.locator(`[data-day="${days[6]}"]`).click();
  await page.getByRole("button", { name: "Block these dates" }).click();
  await expect(page.locator(`[data-day="${days[6]}"]`)).toHaveAttribute("data-blocked", "yes");
  await page.getByRole("button", { name: "Open these dates" }).click();
  await expect(page.locator(`[data-day="${days[6]}"]`)).not.toHaveAttribute("data-blocked", "yes");
});

test("a living room keeps its screen type on the page, though it is saved as a room", async ({ page, request }) => {
  await openListing(page, request, "Bay House", "rooms");
  const adder = topAdder(page);
  await adder.getByLabel(/^Type/).selectOption("living_room");
  await adder.getByRole("button", { name: "Add a space", exact: true }).click();
  const row = page.locator('[data-room="Living room"]');
  await expect(row).toBeVisible();
  await expect(row).toContainText("Living room");
  await expect(row.getByTestId("space-attributes")).not.toContainText("space type");
});

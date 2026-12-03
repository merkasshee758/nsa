import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import { CANCELLATION_OPTIONS } from "../../src/pages/CalendarPricingScreen";
import { openSettingsRow } from "./helpers";

// The Airbnb-style calendar: past days, Shift-click ranges, season lines, warnings, the strip of listings,
// and a dated cancellation policy that shows on its days.
const API = "http://127.0.0.1:8011";
const FIXTURE = "../tests/fixtures/villas-sample.json";

async function importVillas(request: APIRequestContext) {
  const started = await request.post(`${API}/api/imports`, { data: { path: FIXTURE } });
  const { import_id } = (await started.json()) as { import_id: number };
  let state = "running";
  for (let attempt = 0; attempt < 240 && (state === "running" || state === "queued"); attempt++) {
    state = ((await (await request.get(`${API}/api/imports/${import_id}`)).json()) as { state: string }).state;
    if ((state === "running" || state === "queued")) await new Promise((done) => setTimeout(done, 250));
  }
  const workspaces = (await (await request.get(`${API}/api/imports/${import_id}/workspaces`)).json()) as {
    id: number;
    name: string;
    listings: { id: number; name: string }[];
  }[];
  return workspaces.find((w) => w.name === "Ultimate villas sample")!;
}

async function openBayCalendar(page: Page, request: APIRequestContext) {
  const workspace = await importVillas(request);
  const bay = workspace.listings.find((l) => l.name === "Bay House")!;
  await page.goto(`/#/listing/${bay.id}/pricing`);
  await expect(page.getByTestId("calendar")).toBeVisible();
  return { id: bay.id, workspaceId: workspace.id };
}

// The month that is twelve months before today, as the Month dropdown values it.
function monthBack(months: number): { value: string; year: number; month: number } {
  const d = new Date();
  const back = new Date(d.getFullYear(), d.getMonth() - months, 1);
  return { value: `${back.getFullYear()}-${back.getMonth() + 1}`, year: back.getFullYear(), month: back.getMonth() + 1 };
}

test("days before today are greyed as past, and the Month dropdown moves between months", async ({ page, request }) => {
  await openBayCalendar(page, request);
  const past = monthBack(12);
  await page.getByLabel("Month", { exact: true }).selectOption(past.value);
  await expect(page.locator('[data-day^="' + past.year + "-" + String(past.month).padStart(2, "0") + '"]').first()).toHaveAttribute("data-past", "yes");
  await page.getByLabel("Next month").click();
  const after = new Date(past.year, past.month, 1);
  await expect(page.getByLabel("Month", { exact: true })).toHaveValue(`${after.getFullYear()}-${after.getMonth() + 1}`);
});

test("Shift-click chooses a range of days and the panel shows its dates", async ({ page, request }) => {
  await openBayCalendar(page, request);
  const days = await page.locator("[data-day]").evaluateAll((els) => els.map((e) => e.getAttribute("data-day")!));
  await page.locator(`[data-day="${days[10]}"]`).click();
  await page.locator(`[data-day="${days[13]}"]`).click({ modifiers: ["Shift"] });
  // Count the selected days only: the sidebar's light and dark switch also uses aria-pressed.
  await expect(page.getByTestId("calendar").locator('[aria-pressed="true"]')).toHaveCount(4);
  await expect(page.getByTestId("selection-pill")).toBeVisible();
});

test("a season's days carry its colour line, and two seasons on one day show a warning", async ({ page, request }) => {
  const workspace = await importVillas(request);
  const bay = workspace.listings.find((l) => l.name === "Bay House")!;
  await request.post(`${API}/api/listings/${bay.id}/price-rules`, { data: { name: "Winter", amount: "500", frequency: "per_night", scope: "season", season_start: "2027-03-01", season_end: "2027-03-10" } });
  await request.post(`${API}/api/listings/${bay.id}/price-rules`, { data: { name: "Spring", amount: "550", frequency: "per_night", scope: "season", season_start: "2027-03-05", season_end: "2027-03-06" } });
  await page.goto(`/#/listing/${bay.id}/pricing`);
  await page.getByLabel("Month", { exact: true }).selectOption("2027-3");
  await expect(page.locator('[data-day="2027-03-02"]')).toHaveAttribute("data-source", "season");
  await expect(page.locator('[data-day="2027-03-02"] [data-line]')).toHaveAttribute("data-line", /bg-season-/);
  await expect(page.locator('[data-day="2027-03-05"]').getByLabel("Warning")).toBeVisible();
  await expect(page.locator('[data-day="2027-03-02"]').getByLabel("Warning")).toHaveCount(0);
});

// This page only shows the listing you are on. The other listings are on the dashboard.
test("the calendar page has no strip of other listings", async ({ page, request }) => {
  await openBayCalendar(page, request);
  await expect(page.getByTestId("calendar-pricing")).toBeVisible();
  await expect(page.getByTestId("listing-strip")).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Switch to Hill House" })).toHaveCount(0);
});

test("a cancellation policy for chosen days shows on those days and can be removed", async ({ page, request }) => {
  await openBayCalendar(page, request);
  const days = await page.locator("[data-day]").evaluateAll((els) => els.map((e) => e.getAttribute("data-day")!));
  await page.locator(`[data-day="${days[5]}"]`).click();
  await page.locator(`[data-day="${days[7]}"]`).click({ modifiers: ["Shift"] });
  await page.getByRole("button", { name: "Custom settings" }).click();
  await page.getByRole("button", { name: /^Cancellation policy/ }).click();
  await page.getByLabel(/Strict/).check();
  await page.getByTestId("calendar-panel").getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.locator(`[data-day="${days[6]}"]`).getByTitle(/Cancellation for these dates: strict/)).toBeVisible();

  // The dated policy is not counted as the listing's default policy, and is left out of the export.
  await page.locator(`[data-day="${days[6]}"]`).click();
  await page.getByRole("button", { name: "Custom settings" }).click();
  await page.getByRole("button", { name: /^Cancellation policy/ }).click();
  await page.getByRole("button", { name: "Remove the policy for these dates" }).click();
  await expect(page.locator(`[data-day="${days[6]}"]`).getByTitle(/Cancellation for these dates/)).toHaveCount(0);
});

test("an export with a cancellation policy does not contain the help text, and the screen says it is draft wording", async ({ page, request }) => {
  const workspace = await importVillas(request);
  const bay = workspace.listings.find((l) => l.name === "Bay House")!;
  await request.post(`${API}/api/listings/${bay.id}/calendar/change`, {
    data: { action: "cancellation", level: "strict", start: "2027-03-01", end: "2027-03-05" },
  });

  await page.goto(`/#/listing/${bay.id}/pricing`);
  await page.getByLabel("Month", { exact: true }).selectOption("2027-3");
  await page.locator('[data-day="2027-03-02"]').click();
  await page.locator('[data-day="2027-03-03"]').click({ modifiers: ["Shift"] });
  await page.getByRole("button", { name: "Custom settings" }).click();
  await page.getByRole("button", { name: /^Cancellation policy/ }).click();
  await expect(page.getByTestId("draft-wording-note")).toContainText("Draft wording, to be confirmed with Tony");

  const saved = await request.post(`${API}/api/exports`, { data: { mode: "workspaces", ids: [workspace.id] } });
  expect(saved.ok()).toBeTruthy();
  const { file } = (await saved.json()) as { file: string };
  const text = readFileSync(file, "utf-8");
  for (const option of CANCELLATION_OPTIONS) expect(text).not.toContain(option.text);
  expect(text).not.toContain("Draft wording");
});

// The cancellation policy panel fits a 1440 by 900 screen: the page does not scroll, and the panel has no scroll of its own.
test("the cancellation policy panel fits a 1440 by 900 screen", async ({ page, request }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await openBayCalendar(page, request);
  const days = await page.locator("[data-day]").evaluateAll((els) => els.map((e) => e.getAttribute("data-day")!));
  await page.locator(`[data-day="${days[5]}"]`).click();
  await page.locator(`[data-day="${days[7]}"]`).click({ modifiers: ["Shift"] });
  await page.getByRole("button", { name: "Custom settings" }).click();
  await page.getByRole("button", { name: /^Cancellation policy/ }).click();
  await expect(page.getByRole("heading", { name: "Cancellation policy", exact: true })).toBeVisible();
  const overflow = await page.evaluate(() => {
    const aside = document.querySelector("aside");
    return {
      page: document.documentElement.scrollHeight - window.innerHeight,
      panel: aside ? aside.scrollHeight - aside.clientHeight : 0,
    };
  });
  expect(overflow.page).toBeLessThanOrEqual(0);
  expect(overflow.panel).toBeLessThanOrEqual(0);
});

// With every settings row open, the calendar screen still does not scroll at 1440 by 900. Only the settings panel does.
test("the calendar page does not scroll at 1440 by 900, and the settings panel scrolls on its own", async ({ page, request }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await openBayCalendar(page, request);
  for (const title of ["Price details", "Availability settings", "Seasons", "Extra fees"]) {
    await openSettingsRow(page, title);
  }
  const measure = await page.evaluate(() => {
    const aside = document.querySelector("aside[data-testid='calendar-panel']") as HTMLElement | null;
    return {
      pageOverflow: document.documentElement.scrollHeight - window.innerHeight,
      panelScrolls: aside ? getComputedStyle(aside).overflowY : "missing",
    };
  });
  expect(measure.pageOverflow).toBeLessThanOrEqual(0);
  expect(measure.panelScrolls).toBe("auto");
});

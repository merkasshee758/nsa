import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import { openSettingsRow } from "./helpers";

// Season dates from rate names (review, use, undo), the weekly-only day on the calendar, and the fee switch.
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

async function addRate(request: APIRequestContext, listing: number, body: Record<string, unknown>) {
  const response = await request.post(`${API}/api/listings/${listing}/price-rules`, { data: body });
  expect(response.ok()).toBeTruthy();
}

test("a date range in a rate name is suggested, saved only when used, and can be undone", async ({ page, request }) => {
  const workspace = await importVillas(request);
  const bay = workspace.listings.find((l) => l.name === "Bay House")!;
  await addRate(request, bay.id, {
    name: "Bay House – Low Season Rates: May 1 -Nov 18th $6,720/week",
    amount: "6720",
    frequency: "flat",
    kind: "rate",
  });

  await page.goto(`/#/season-dates/${workspace.id}`);
  const row = page.getByTestId("season-row").filter({ hasText: "Bay House – Low Season Rates" });
  await expect(row).toBeVisible();
  await expect(row).toContainText("2027-05-01");
  await expect(row).toContainText("2027-11-18");

  await row.getByRole("button", { name: "Use", exact: true }).click();
  await expect(page.getByText(/Saved season dates for 1 rate/)).toBeVisible();
  await expect(page.getByTestId("season-row").filter({ hasText: "Bay House – Low Season Rates" })).toHaveCount(0);

  await page.getByRole("button", { name: "Undo this batch" }).click();
  await expect(page.getByText("Undone. The season dates from that batch are cleared.")).toBeVisible();
  await expect(page.getByTestId("season-row").filter({ hasText: "Bay House – Low Season Rates" })).toBeVisible();
});

test("a weekly-only day shows its weekly price in a season colour, and no nightly price", async ({ page, request }) => {
  const workspace = await importVillas(request);
  const bay = workspace.listings.find((l) => l.name === "Bay House")!;
  // Take the nightly default off, so this listing is weekly only.
  const month = (await (await request.get(`${API}/api/listings/${bay.id}/calendar?year=2027&month=5`)).json()) as {
    default: { link_id: number } | null;
  };
  if (month.default) await request.delete(`${API}/api/listings/${bay.id}/rule-links/${month.default.link_id}`);
  await addRate(request, bay.id, {
    name: "Low season weekly rate",
    amount: "6720",
    frequency: "flat",
    kind: "rate",
    season_start: "2027-05-01",
    season_end: "2027-05-20",
  });

  await page.goto(`/#/listing/${bay.id}/pricing`);
  await page.getByLabel("Month", { exact: true }).selectOption("2027-5");
  const day = page.locator('[data-day="2027-05-10"]');
  await expect(day.getByTestId("weekly-day")).toHaveText("$6,720/wk");
  await expect(day).toHaveAttribute("data-source", "none");
  await expect(page.locator('[data-day="2027-05-25"]').getByTestId("weekly-day")).toHaveCount(0);
});

test("a flat charge counts as a fee until the switch says it is a stay price", async ({ page, request }) => {
  const workspace = await importVillas(request);
  const bay = workspace.listings.find((l) => l.name === "Bay House")!;
  await addRate(request, bay.id, { name: "Lost keys", amount: "50", frequency: "flat", kind: "fee" });

  await page.goto(`/#/listing/${bay.id}/pricing`);
  await openSettingsRow(page, "Extra fees");
  const fee = page.getByTestId("fee-row");
  await expect(fee.getByText("Counted as a fee")).toBeVisible();
  await fee.getByRole("switch", { name: "This is a stay price, not a fee" }).click();

  await expect(page.getByTestId("fee-row")).toHaveCount(0);
  await openSettingsRow(page, "Price details");
  await expect(page.getByTestId("stay-prices").getByLabel("Lost keys")).toHaveValue("50.00");
});

import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import { openSettingsRow, undoLast } from "./helpers";

// Each test imports its own copy of the price check fixture and works only inside that workspace.
const API = "http://127.0.0.1:8011";
const FIXTURE = "../tests/fixtures/price-check.json";

async function importSample(request: APIRequestContext) {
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
  const workspace = workspaces.find((w) => w.name === "Price check sample");
  expect(workspace).toBeTruthy();
  return workspace!;
}

function item(page: Page, text: string) {
  return page.getByTestId("flag-item").filter({ hasText: text });
}

test("each kind of price check is shown with its reason", async ({ page, request }) => {
  const workspace = await importSample(request);
  await page.goto(`/#/prices/${workspace.id}`);
  const section = page.getByTestId(`price-section-${workspace.id}`);
  await expect(section).toBeVisible();

  // Weekly price stored per night: flagged as importer-unsafe, not converted.
  const weekly = item(page, "Villa Pine weekly rate");
  await expect(weekly).toContainText("importer-unsafe");
  await expect(weekly).toContainText("Weekly price stored per night");
  await expect(weekly).toContainText("Not converted");

  // Duplicate of a rate named after the listing: the copy is flagged, and the named one is kept.
  const copy = item(page, "High season weekly price");
  await expect(copy).toContainText("Possible duplicate rate on this listing");
  await expect(copy).toContainText("Villa Pine – High season weekly rate");

  // Price named after another listing in the workspace.
  const elsewhere = item(page, "Villa Pine sunset price");
  await expect(elsewhere).toContainText("Price may belong to another listing");
  await expect(elsewhere).toContainText("Villa Pine");

  // Same amount but different names (fees, and high and low season): not flagged.
  await expect(item(page, "Late arrival fee")).toHaveCount(0);
  await expect(item(page, "Cottage Rose").filter({ hasText: "Lost keys" })).toHaveCount(0);

  // The clean listing is not shown.
  await expect(section.getByText("Cottage Ash")).toHaveCount(0);
});

test("Keep marks a price as checked and it is not shown again", async ({ page, request }) => {
  const workspace = await importSample(request);
  await page.goto(`/#/prices/${workspace.id}`);
  await item(page, "Villa Pine weekly rate").getByRole("button", { name: "Keep", exact: true }).click();
  await expect(page.getByText("Marked as checked")).toBeVisible();
  await expect(item(page, "Villa Pine weekly rate")).toHaveCount(0);
  await page.reload();
  await expect(item(page, "Villa Pine weekly rate")).toHaveCount(0);
});

test("Unlink removes the price from this listing only", async ({ page, request }) => {
  const workspace = await importSample(request);
  await page.goto(`/#/prices/${workspace.id}`);
  await item(page, "Villa Pine sunset price").getByRole("button", { name: "Unlink from this listing" }).click();
  await expect(page.getByText("Unlinked from this listing")).toBeVisible();
  await expect(item(page, "Villa Pine sunset price")).toHaveCount(0);
  // The other listing's flag is still there.
  await expect(item(page, "Villa Pine weekly rate")).toHaveCount(1);
});

test("Merge duplicate shows both prices, and only removes the copy after confirmation", async ({ page, request }) => {
  const workspace = await importSample(request);
  await page.goto(`/#/prices/${workspace.id}`);
  const copy = item(page, "High season weekly price");
  await copy.getByRole("button", { name: "Merge duplicate" }).click();

  // Both prices side by side, before anything is removed.
  await expect(copy.getByText("Removed from this listing")).toBeVisible();
  await expect(copy.getByRole("cell", { name: "Villa Pine – High season weekly rate", exact: true })).toBeVisible();
  await expect(copy.getByText("no season dates")).toHaveCount(2);

  // Cancel leaves the price where it is.
  await copy.getByRole("button", { name: "Cancel", exact: true }).click();
  await expect(item(page, "High season weekly price")).toHaveCount(1);

  // Confirm removes only the copy, and the named rate stays.
  await item(page, "High season weekly price").getByRole("button", { name: "Merge duplicate" }).click();
  await item(page, "High season weekly price").getByRole("button", { name: "Confirm merge" }).click();
  await expect(page.getByText("Duplicate merged away from this listing")).toBeVisible();
  await expect(item(page, "High season weekly price")).toHaveCount(0);
});

test("an action can be undone from the listing's History, and the flag comes back", async ({ page, request }) => {
  const workspace = await importSample(request);
  const villa = workspace.listings.find((l) => l.name === "Villa Pine")!;
  await page.goto(`/#/prices/${workspace.id}`);
  await item(page, "Villa Pine weekly rate").getByRole("button", { name: "Keep", exact: true }).click();
  await expect(item(page, "Villa Pine weekly rate")).toHaveCount(0);

  await page.goto(`/#/listing/${villa.id}`);
  await undoLast(page);
  await page.goto(`/#/prices/${workspace.id}`);
  await expect(item(page, "Villa Pine weekly rate")).toHaveCount(1);
});

test("the workspace list shows how many prices to check", async ({ page, request }) => {
  const workspace = await importSample(request);
  await page.goto("/#/");
  await page.getByLabel("Search by name").fill("Price check sample");
  // Earlier tests imported the same sample, so find this import's row by its workspace id.
  const link = page.locator(`a[href="#/prices/${workspace.id}"]`);
  await expect(link).toHaveText("3 to check");
  await link.click();
  await expect(page.getByTestId(`price-section-${workspace.id}`)).toBeVisible();
});

test("a weekly price stored as flat reads as a week on the pricing screen, and is not changed", async ({ page, request }) => {
  const workspace = await importSample(request);
  const ash = workspace.listings.find((l) => l.name === "Cottage Ash")!;
  await page.goto(`/#/listing/${ash.id}/pricing`);
  // A weekly price reads as a week, with its nights, and the stored amount is not changed.
  await openSettingsRow(page, "Price details");
  await expect(page.getByTestId("weekly-line")).toHaveText("$2,500 per week (7 nights)");
  await expect(page.getByTestId("weekly-rates").getByLabel(/weekly rate/i).first()).toHaveValue("2500.00");
});

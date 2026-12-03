import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import { openCard, openDashboard, openMissing, openSection, openSettingsRow, setDefaultPrice, undoLast } from "./helpers";

// The page tests' own back end (see playwright.config.ts), started with a fresh, empty database.
// Each test imports the fixture itself and opens the workspace that import created, found by its id.
const API = "http://127.0.0.1:8011";
const FIXTURE = "../tests/fixtures/usvi-shape-sample.json";
const COTTAGE_WORKSPACE = "Shape sample cottage";

async function waitForImport(request: APIRequestContext, importId: number): Promise<void> {
  let state = "running";
  for (let attempt = 0; attempt < 240 && (state === "running" || state === "queued"); attempt++) {
    const progress = (await (await request.get(`${API}/api/imports/${importId}`)).json()) as { state: string };
    state = progress.state;
    if ((state === "running" || state === "queued")) await new Promise((done) => setTimeout(done, 250));
  }
  expect(state).toBe("done");
}

// Imports the fixture for this test and returns the workspace and listing it created.
async function importFixture(request: APIRequestContext) {
  const started = await request.post(`${API}/api/imports`, { data: { path: FIXTURE } });
  expect(started.ok()).toBeTruthy();
  const { import_id } = (await started.json()) as { import_id: number };
  await waitForImport(request, import_id);
  const workspaces = (await (await request.get(`${API}/api/imports/${import_id}/workspaces`)).json()) as {
    id: number;
    name: string;
    listings: { id: number; name: string }[];
  }[];
  const workspace = workspaces.find((w) => w.name === COTTAGE_WORKSPACE);
  expect(workspace, "the fixture's cottage workspace").toBeTruthy();
  const listing = workspace!.listings.find((l) => l.name === "Cottage");
  expect(listing, "the fixture's Cottage listing").toBeTruthy();
  return { workspace: workspace!, listing: listing! };
}

// Opens the Cottage listing of the workspace this test imported, on its dashboard.
async function openCottage(page: Page, request: APIRequestContext): Promise<void> {
  const { workspace } = await importFixture(request);
  await page.goto(`/#/workspace/${workspace.id}`);
  await openCard(page, "Cottage");
  await expect(page.getByTestId("tile-pricing")).toBeVisible();
}

test("set a default price, see the missing item go, reload, keep it, then undo", async ({ page, request }) => {
  await openCottage(page, request);
  await expect((await openMissing(page)).getByText("No price yet", { exact: true })).toBeVisible();

  await openSection(page, "pricing");
  await openSettingsRow(page, "Price details");
  await setDefaultPrice(page, "400");
  await expect(page.getByText("Saved at")).toBeVisible();
  await expect((await openMissing(page)).getByText("No price yet", { exact: true })).toHaveCount(0);

  await page.reload();
  await expect((await openMissing(page)).getByText("No price yet", { exact: true })).toHaveCount(0);
  await openSection(page, "pricing");
  await openSettingsRow(page, "Price details");
  await expect(page.getByLabel(/Default price in dollars/)).toHaveValue("400.00");

  await undoLast(page);
  await expect((await openMissing(page)).getByText("No price yet", { exact: true })).toBeVisible();
});

test("the app reopens the listing that was open last", async ({ page, request }) => {
  await openCottage(page, request);
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Cottage", exact: true })).toBeVisible();
});

test("import a file from the page, then open its workspace", async ({ page, request }) => {
  await page.goto("/#/import");
  await page.getByLabel("Import a file").first().setInputFiles("../tests/fixtures/export-cleanup.json");
  await expect(page.getByText("export-cleanup.json: done")).toBeVisible({ timeout: 30000 });

  // The import that was just made is the newest one. Open the workspace it created.
  const recent = (await (await request.get(`${API}/api/imports-recent`)).json()) as { id: number }[];
  const workspaces = (await (await request.get(`${API}/api/imports/${recent[0].id}/workspaces`)).json()) as {
    id: number;
    name: string;
  }[];
  expect(workspaces.length).toBeGreaterThan(0);
  await page.goto(`/#/workspace/${workspaces[0].id}`);
  await expect(page.getByRole("heading", { name: workspaces[0].name, exact: true })).toBeVisible();
});

test("a business head office typed in the box is kept after a save and a refresh", async ({ page, request }) => {
  await openCottage(page, request);
  await openSection(page, "locations");
  const headOffice = () => page.getByRole("list", { name: "Pins" }).getByRole("button", { name: /Headquarters/ });
  await headOffice().click();
  const panel = page.getByTestId("pin-panel");
  await panel.getByLabel("Address").fill("1 Harbour Road, Cruz Bay");
  await panel.getByLabel("Latitude, Longitude").fill("18.3419, -64.7450");

  const saved = page.waitForResponse((r) => r.request().method() === "POST" && r.url().includes("/locations/save"));
  await page.getByRole("button", { name: "Save location" }).click();
  expect((await saved).ok()).toBeTruthy();
  await expect(page.getByText(/^Saved at/)).toBeVisible();

  await page.reload();
  await headOffice().click();
  await expect(page.getByTestId("pin-panel").getByLabel("Address")).toHaveValue("1 Harbour Road, Cruz Bay");
  await expect(page.getByTestId("pin-panel").getByLabel("Latitude, Longitude")).toHaveValue("18.3419, -64.745");
});

test("add a house rules policy by answering the plain question", async ({ page, request }) => {
  await openCottage(page, request);
  await openSection(page, "policies");

  await page.getByRole("button", { name: "Add policy", exact: true }).click();
  const form = page.getByTestId("policy-form");
  await form.getByLabel("What sort of policy?").selectOption("house_rules");
  await form.getByLabel("Write the house rules").fill("No parties, quiet after 10 PM");
  await form.getByRole("button", { name: "Save policy", exact: true }).click();

  await expect(page.getByText("House rules", { exact: true })).toBeVisible();
  await expect(page.getByText("No parties, quiet after 10 PM")).toBeVisible();
});

test("a price change shows the score before and after, and the fixed item", async ({ page, request }) => {
  await openCottage(page, request);
  await openSection(page, "pricing");
  await openSettingsRow(page, "Price details");

  await setDefaultPrice(page, "250");
  await expect(page.getByText(/Score \d+% → \d+%/)).toBeVisible();
  await expect(page.getByText("✓ Fixed: Price").first()).toBeVisible();

  await undoLast(page);
  await expect((await openMissing(page)).getByText("No price yet", { exact: true })).toBeVisible();
});

test("a second price leaves the score unchanged, and the page says why", async ({ page, request }) => {
  await openCottage(page, request);
  await openSection(page, "pricing");
  await openSettingsRow(page, "Price details");

  await setDefaultPrice(page, "250");
  await expect(page.getByText("✓ Fixed: Price").first()).toBeVisible();

  await setDefaultPrice(page, "300");
  await expect(
    page.getByText("Score unchanged: this listing already had a price, so another price does not change the score."),
  ).toBeVisible();

  // Undo both changes so the listing is back to no price.
  await undoLast(page);
  await undoLast(page);
  await expect((await openMissing(page)).getByText("No price yet", { exact: true })).toBeVisible();
});

test("edit an amenity's quantity in the form and see it kept", async ({ page, request }) => {
  await openCottage(page, request);
  await openSection(page, "rooms");

  // Add a counted amenity, then open its Edit form.
  await page.getByLabel("Add an amenity").first().selectOption({ label: "Backup generator" });
  await page.getByLabel("Quantity").first().fill("1");
  await page.getByRole("button", { name: "Add amenity" }).first().click();
  // The row is the amenity's own list item; its text changes with the quantity, so match the name.
  const row = page.locator("li:not(:has(li))").filter({ hasText: "Backup generator" });
  await expect(row).toBeVisible();
  await row.getByRole("button", { name: "Edit", exact: true }).click();

  // The form opens filled in with the current quantity.
  await expect(row.getByLabel("Quantity")).toHaveValue("1");
  const saved = page.waitForResponse((r) => r.request().method() === "PATCH" && r.url().includes("/amenities/"));
  await row.getByLabel("Quantity").fill("2");
  expect((await saved).ok()).toBeTruthy();
  await row.getByRole("button", { name: "Done", exact: true }).click();

  await page.reload();
  await openSection(page, "rooms");
  const edited = page.locator("li:not(:has(li))").filter({ hasText: "Backup generator × 2" });
  await expect(edited).toBeVisible();

  // Remove it again so the listing is back the way it was.
  await edited.getByRole("button", { name: "Remove" }).click();
  await expect(page.locator("li:not(:has(li))").filter({ hasText: "Backup generator ×" })).toHaveCount(0);
});

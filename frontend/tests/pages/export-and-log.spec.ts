import { expect, test, type APIRequestContext } from "@playwright/test";

// Each test imports its own copy of the price check fixture, then exports or reads the log for it.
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
  }[];
  const workspace = workspaces.find((w) => w.name === "Price check sample");
  expect(workspace).toBeTruthy();
  return workspace!;
}

test("export a workspace from its page and see the saved file, counts and drafts", async ({ page, request }) => {
  const workspace = await importSample(request);
  await page.goto(`/#/workspace/${workspace.id}`);
  await page.getByRole("button", { name: "Export this business" }).click();

  const result = page.getByTestId("export-result");
  await expect(result).toContainText(/Saved as export-.*\.json/);
  await expect(result).toContainText("Report: export-");
  await expect(result).toContainText("Exported as draft until a cancellation policy is added (3)");
  await expect(result).toContainText("Left out, and why");
});

test("select a workspace on the Workspaces page and export only it", async ({ page, request }) => {
  const workspace = await importSample(request);
  await page.goto("/#/");
  await page.getByLabel("Search by name").fill("Price check sample");
  const row = page.locator("li").filter({ has: page.locator(`a[href="#/workspace/${workspace.id}"]`) });
  await expect(row).toBeVisible();

  const exportSelected = page.getByRole("button", { name: "Export 0 selected workspaces" });
  await expect(exportSelected).toBeDisabled();
  await row.getByRole("checkbox").check();
  await page.getByRole("button", { name: "Export 1 selected workspace", exact: true }).click();
  await expect(page.getByTestId("export-result")).toContainText(/Saved as export-.*\.json/);
});

test("the activity log lists the newest entries, filters by workspace, and downloads as CSV", async ({ page, request }) => {
  const workspace = await importSample(request);
  await page.goto("/#/log");
  await expect(page.getByRole("heading", { name: "Activity log" })).toBeVisible();

  await page.getByLabel("Workspace").fill("Price check sample");
  await expect(page.getByText(/^Showing 1 to \d+ of \d+/)).toBeVisible();
  // Newest first: the first row is the most recent entry for this workspace.
  const rows = page.locator("tbody tr");
  await expect(rows.first()).toContainText("Price check sample");

  const csv = page.getByRole("link", { name: "Download CSV" });
  await expect(csv).toHaveAttribute("href", /\/api\/log\.csv\?.*workspace=Price/);
  const body = await (await request.get(`${API}/api/log.csv?workspace_id=${workspace.id}`)).text();
  expect(body.split(/\r?\n/)[0]).toBe("id,when,workspace,listing,action,field,old_value,new_value,file_name,record,message,error");
  expect(body).toContain("Price check sample");
});

test("errors only shows only error lines, and the page is paged", async ({ page, request }) => {
  await importSample(request);
  await page.goto("/#/log");
  await page.getByLabel("Errors only").check();
  await expect(page.getByText(/^Showing/)).toBeVisible();
  // Every row shown is marked as an error, or there are none.
  const rows = page.locator("tbody tr");
  const count = await rows.count();
  for (let i = 0; i < count; i++) {
    await expect(rows.nth(i)).toContainText("error");
  }
  await page.getByLabel("Errors only").uncheck();
  await expect(page.getByRole("button", { name: "Older" })).toBeVisible();
});

test("the Workspaces stat cards show totals across every business, not only the page", async ({ page, request }) => {
  await importSample(request);
  const all = (await (await request.get(`${API}/api/workspaces?limit=1`)).json()) as {
    total: number;
    totals: { businesses: number; listings: number; ready: number; to_check: number };
  };
  await page.goto("/#/");
  await expect(page.getByText("Businesses", { exact: true })).toBeVisible();
  const card = (label: string) => page.getByText(label, { exact: true }).locator("xpath=..");
  await expect(card("Businesses").getByText(String(all.totals.businesses), { exact: true })).toBeVisible();
  await expect(card("Listings").getByText(String(all.totals.listings), { exact: true })).toBeVisible();
  await expect(card("Ready").getByText(`${all.totals.ready} of ${all.totals.listings}`, { exact: true })).toBeVisible();
  await expect(card("Prices to check").getByText(String(all.totals.to_check), { exact: true })).toBeVisible();
  expect(all.total).toBeLessThanOrEqual(all.totals.businesses);
});

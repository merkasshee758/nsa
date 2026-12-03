import { expect, test, type APIRequestContext } from "@playwright/test";

// A workspace of 500 listings. The server pages, searches and filters them, so the page stays quick.
const API = "http://127.0.0.1:8011";
const FIXTURE = "../tests/fixtures/large-workspace.json";

async function importLarge(request: APIRequestContext): Promise<{ id: number }> {
  const started = await request.post(`${API}/api/imports`, { data: { path: FIXTURE } });
  expect(started.ok()).toBeTruthy();
  const { import_id } = (await started.json()) as { import_id: number };
  let state = "running";
  for (let attempt = 0; attempt < 480 && (state === "running" || state === "queued"); attempt++) {
    state = ((await (await request.get(`${API}/api/imports/${import_id}`)).json()) as { state: string }).state;
    if ((state === "running" || state === "queued")) await new Promise((done) => setTimeout(done, 250));
  }
  expect(state).toBe("done");
  const workspaces = (await (await request.get(`${API}/api/imports/${import_id}/workspaces`)).json()) as {
    id: number;
    name: string;
  }[];
  return workspaces.find((w) => w.name === "Large sample")!;
}

test("a 500 listing workspace is paged, searched and filtered on the server", async ({ page, request }) => {
  const workspace = await importLarge(request);
  await page.goto(`/#/workspace/${workspace.id}`);
  const grid = page.getByTestId("listing-grid");
  await expect(page.getByText("Showing 1 to 24 of 500")).toBeVisible();
  await expect(grid.getByTestId("listing-card")).toHaveCount(24);

  await page.getByRole("button", { name: "Next", exact: true }).click();
  await expect(page.getByText("Showing 25 to 48 of 500")).toBeVisible();
  await expect(grid.getByTestId("listing-card").first()).toContainText("Lot 025");

  await page.getByLabel("Search listings").fill("Lot 417");
  await expect(page.getByText("Showing 1 to 1 of 1")).toBeVisible();
  await expect(grid.getByTestId("listing-card")).toHaveCount(1);
  await expect(grid.getByTestId("listing-card")).toContainText("Lot 417");

  await page.getByLabel("Search listings").fill("");
  await page.getByLabel("Status").selectOption("ready");
  await expect(page.getByText("No listings match")).toBeVisible();
  await page.getByLabel("Status").selectOption("all");
  await expect(page.getByText("Showing 1 to 24 of 500")).toBeVisible();
});

test("a listing in the 500 workspace shows its neighbours in the strip", async ({ page, request }) => {
  const workspace = await importLarge(request);
  await page.goto(`/#/workspace/${workspace.id}`);
  await page.getByLabel("Search listings").fill("Lot 010");
  await page.getByTestId("listing-card").first().click();
  await expect(page.getByRole("heading", { name: "Lot 010", exact: true })).toBeVisible();
  for (const name of ["Lot 007", "Lot 008", "Lot 009", "Lot 011", "Lot 012", "Lot 013"]) {
    await expect(page.getByRole("link", { name: new RegExp(name) })).toBeVisible();
  }
  // The strip is only a window: a listing far away is not shown.
  await expect(page.getByRole("link", { name: /Lot 300/ })).toHaveCount(0);
});

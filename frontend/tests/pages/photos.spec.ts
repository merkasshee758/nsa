import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import { openCard, openMissing, openSection, undoLast } from "./helpers";

// Each test imports its own copy of the price check fixture and opens its Villa Pine listing (no photos yet).
const API = "http://127.0.0.1:8011";
const FIXTURE = "../tests/fixtures/price-check.json";
const PHOTO = "https://photos.example.com/villas/pine-front.jpg";
const POOL = "https://photos.example.com/villas/pine-pool.jpg";
const AIRBNB = "https://a0.muscache.com/im/pictures/villa-front.jpg";

async function openVillaPine(page: Page, request: APIRequestContext): Promise<void> {
  // Photos from photos.example.com are allowed only once that website is approved in Settings.
  // Approving it again returns an error saying it is already on the list, which is fine.
  await request.post(`${API}/api/settings/photo-sources`, { data: { domain: "photos.example.com" } });
  const started = await request.post(`${API}/api/imports`, { data: { path: FIXTURE } });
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
  const workspace = workspaces.find((w) => w.name === "Price check sample")!;
  await page.goto(`/#/workspace/${workspace.id}`);
  await openCard(page, "Villa Pine");
  await openSection(page, "photos");
}

function photosCard(page: Page) {
  return page.locator("section").filter({ has: page.getByRole("heading", { name: "Photos", exact: true }) });
}

async function addLinks(page: Page, links: string) {
  await photosCard(page).getByLabel("Photo links, one per line (https only)").fill(links);
  await photosCard(page).getByRole("button", { name: "Add photos" }).click();
}

test("add a photo: the photo item is ticked and the score rises", async ({ page, request }) => {
  await openVillaPine(page, request);
  expect(await (await openMissing(page)).getByText("No photo", { exact: true }).count()).toBeGreaterThan(0);
  await openSection(page, "photos");
  await addLinks(page, PHOTO);
  await expect(page.getByText("✓ Fixed: Photo")).toBeVisible();
  await expect(page.getByText(/Score \d+% → \d+%/)).toBeVisible();
  await expect(photosCard(page).getByText("pine-front.jpg", { exact: true })).toBeVisible();
  await expect((await openMissing(page)).getByText("No photo", { exact: true })).toHaveCount(0);
});

test("an airbnb link is not allowed and does not tick the photo item", async ({ page, request }) => {
  await openVillaPine(page, request);
  await addLinks(page, AIRBNB);
  const select = photosCard(page).getByLabel(/Permission for/);
  await expect(select).toHaveValue("not_allowed");
  await expect(page.getByText("✓ Fixed: Photo")).toHaveCount(0);
});

test("a link from an unapproved website starts as not set", async ({ page, request }) => {
  await openVillaPine(page, request);
  await addLinks(page, "https://unknown-villa-site.example/front.jpg");
  await expect(photosCard(page).getByLabel(/Permission for/)).toHaveValue("");
});

test("set a cover: one cover per listing, kept after a refresh", async ({ page, request }) => {
  await openVillaPine(page, request);
  await addLinks(page, `${PHOTO}\n${POOL}`);
  await expect(photosCard(page).getByText("pine-pool.jpg", { exact: true })).toBeVisible();

  const poolRow = photosCard(page).getByRole("listitem").filter({ hasText: "pine-pool.jpg" });
  await poolRow.getByRole("button", { name: "Set as cover" }).click();
  await expect(poolRow.getByText("Cover", { exact: true })).toBeVisible();
  await expect(photosCard(page).getByText("Cover", { exact: true })).toHaveCount(1);

  await page.reload();
  await expect(photosCard(page).getByRole("listitem").filter({ hasText: "pine-pool.jpg" }).getByText("Cover", { exact: true })).toBeVisible();
});

test("remove a photo, then undo brings it back", async ({ page, request }) => {
  await openVillaPine(page, request);
  await addLinks(page, PHOTO);
  await expect(photosCard(page).getByText("pine-front.jpg", { exact: true })).toBeVisible();
  await photosCard(page).getByRole("button", { name: "Remove" }).click();
  await expect(photosCard(page).getByText("pine-front.jpg", { exact: true })).toHaveCount(0);
  await undoLast(page);
  await openSection(page, "photos");
  await expect(photosCard(page).getByText("pine-front.jpg", { exact: true })).toBeVisible();
});

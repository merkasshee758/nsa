import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

// A workspace with three buildings and a car (tests/fixtures/villas-sample.json). Each test imports its own copy.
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

async function openListingSection(page: Page, request: APIRequestContext, name: string, section = "rooms") {
  const workspace = await importVillas(request);
  const listing = workspace.listings.find((l) => l.name === name)!;
  await page.goto(`/#/listing/${listing.id}/${section}`);
  return listing;
}

const roomsCard = (page: Page) =>
  page.locator("section").filter({ has: page.getByRole("heading", { name: "Spaces and amenities", exact: true }) });

test("Bay House shows only Bay House, its rooms and its pool", async ({ page, request }) => {
  await openListingSection(page, request, "Bay House");
  const rooms = roomsCard(page);
  await expect(rooms.getByText("Bay House", { exact: true })).toBeVisible();
  await expect(rooms.getByText("Bedroom 1", { exact: true })).toBeVisible();
  await expect(rooms.getByText("Hill House", { exact: true })).toHaveCount(0);
  await expect(rooms.getByText("Jeep Sample", { exact: true })).toHaveCount(0);
});

test("the pool's amenity editor stays open with the typed text, after autosave", async ({ page, request }) => {
  await openListingSection(page, request, "Bay House");
  const hotTub = page.locator("li:not(:has(li))").filter({ hasText: "Hot tub" });
  await hotTub.getByRole("button", { name: "Edit", exact: true }).click();
  const seats = hotTub.getByLabel("Seats");
  await seats.click();
  await seats.fill("");
  await seats.pressSequentially("1234567", { delay: 700 });
  // Autosave runs about a second after each pause. Wait past the save banner (8 seconds), then check.
  await page.waitForTimeout(9000);
  await expect(hotTub.getByLabel("Seats")).toHaveValue("1234567");
  await expect(hotTub.getByText("Edit Hot tub")).toBeVisible();
});

test("a room name typed slowly keeps the text and the editor open", async ({ page, request }) => {
  await openListingSection(page, request, "Bay House");
  const hotTub = page.locator("li:not(:has(li))").filter({ hasText: "Hot tub" });
  await hotTub.getByRole("button", { name: "Edit", exact: true }).click();
  const roomName = page.getByLabel("Space", { exact: true }).first();
  await roomName.click();
  await roomName.fill("");
  await roomName.pressSequentially("Master suite", { delay: 700 });
  await page.waitForTimeout(9000);
  await expect(page.getByLabel("Space", { exact: true }).first()).toHaveValue("Master suite");
  await expect(hotTub.getByText("Edit Hot tub")).toBeVisible();
});

test("a building with no rooms creates rooms from the description, after a preview and a confirm", async ({ page, request }) => {
  await openListingSection(page, request, "Ridge House listing");
  const box = page.getByTestId("rooms-from-description");
  await expect(box).toBeVisible();
  await box.getByLabel("Description").fill("4 bedrooms, 7 bathrooms");
  await box.getByRole("button", { name: "Read the counts", exact: true }).click();
  await expect(box.getByText("This will create 11 spaces inside Ridge House")).toBeVisible();
  // Nothing is created until the confirm.
  await expect(roomsCard(page).getByText("Bedroom 1", { exact: true })).toHaveCount(0);
  await box.getByRole("button", { name: "Create these 11 rooms", exact: true }).click();
  await expect(roomsCard(page).getByText("Bedroom 4", { exact: true })).toBeVisible();
  await expect(roomsCard(page).getByText("Bathroom 7", { exact: true })).toBeVisible();
  await expect(page.getByTestId("rooms-from-description")).toHaveCount(0);
});

test("a pool's length, width, depth and yes/no attributes are saved and kept after a reload", async ({ page, request }) => {
  const listing = await openListingSection(page, request, "Bay House");
  const attributes = page.locator('[data-room="Pool"]').getByTestId("space-attributes");
  await expect(attributes.getByText("Details of Pool")).toBeVisible();
  await attributes.getByLabel("Length (feet)").fill("30");
  await attributes.getByLabel("Width (feet)").fill("15");
  await attributes.getByLabel("Depth (feet)").fill("6");
  await attributes.getByLabel("Heated").selectOption("yes");
  await attributes.getByLabel("Saltwater").selectOption("no");
  await attributes.getByLabel("Fenced").selectOption("yes");
  await page.waitForTimeout(2500);
  await page.goto(`/#/listing/${listing.id}/rooms`);
  const after = page.locator('[data-room="Pool"]').getByTestId("space-attributes");
  await expect(after.getByLabel("Length (feet)")).toHaveValue("30");
  await expect(after.getByLabel("Width (feet)")).toHaveValue("15");
  await expect(after.getByLabel("Heated")).toHaveValue("yes");
  await expect(after.getByLabel("Saltwater")).toHaveValue("no");
});

test("a bedroom is offered only the amenities that fit a room", async ({ page, request }) => {
  await openListingSection(page, request, "Bay House");
  const bedroom = page.locator('[data-room="Bedroom 1"]');
  await expect(bedroom).toBeVisible();
  const choices = bedroom.getByLabel("Add an amenity").locator("option");
  // Wait for the list to draw (the first option is always there), then check what is and is not offered.
  await expect(choices.filter({ hasText: "King bed" })).toHaveCount(1);
  await expect(choices.filter({ hasText: "Wi-Fi" })).toHaveCount(0);
  await expect(choices.filter({ hasText: /vehicle|Jeep|Boat/i })).toHaveCount(0);
});

test("an amenity can take a detail that is not on the list, and it is kept", async ({ page, request }) => {
  await openListingSection(page, request, "Bay House");
  const hotTub = page.locator("li:not(:has(li))").filter({ hasText: "Hot tub" });
  await hotTub.getByRole("button", { name: "Edit", exact: true }).click();
  await hotTub.getByRole("button", { name: "Add another detail", exact: true }).click();
  await hotTub.getByLabel("Feature 1").fill("Mood lights");
  await hotTub.getByLabel("Description 1").fill("blue");
  await page.waitForTimeout(2500);
  await page.reload();
  await page.goto(page.url());
  const row = page.locator("li:not(:has(li))").filter({ hasText: "Hot tub" });
  await expect(row.getByText("Mood lights: blue (not on the list)")).toBeVisible();
});

import { expect, test, type Page } from "@playwright/test";
import { openLocationsSample } from "./helpers";
import { stopMapbox } from "./map-helpers";

// Every location test opens its own copy of the locations sample, and never reaches Mapbox or OpenStreetMap.
test.beforeEach(async ({ context }) => stopMapbox(context));

const pins = (page: Page) => page.getByRole("list", { name: "Pins" });
const panel = (page: Page) => page.getByTestId("pin-panel");

async function selectPin(page: Page, label: string) {
  await pins(page).getByRole("button", { name: new RegExp(label) }).first().click();
}

async function saveRequest(page: Page): Promise<{ changes: Record<string, unknown>[] }> {
  const request = await page.waitForRequest((r) => r.method() === "POST" && r.url().includes("/locations/save"));
  return JSON.parse(request.postData() ?? "{}");
}

test("a new guest pin saves to the listing with the role chosen for it, and survives a reload", async ({ page, request }) => {
  await openLocationsSample(page, request, "Villa Sample stay");
  await page.getByRole("button", { name: "Add a guest pin" }).click();
  await panel(page).getByLabel("Role").selectOption("dropoff");
  await panel(page).getByLabel("Address").fill("Red Hook ferry dock");
  await panel(page).getByLabel("Latitude, Longitude").fill("18.4, -64.8");
  await expect(page.getByText("Unsaved changes")).toBeVisible();

  const sent = saveRequest(page);
  await page.getByRole("button", { name: "Save location" }).click();
  const body = await sent;
  expect(body.changes).toEqual([
    { op: "point", id: null, role: "dropoff", address: "Red Hook ferry dock", latitude: 18.4, longitude: -64.8 },
  ]);

  await page.reload();
  await expect(pins(page).getByRole("button", { name: /Dropoff/ })).toContainText("18.4, -64.8");
});

test("a Headquarters pin saves to the business's own location, not to a guest point", async ({ page, request }) => {
  await openLocationsSample(page, request, "Villa Sample stay");
  await selectPin(page, "Headquarters");
  await panel(page).getByLabel("Latitude, Longitude").fill("18.3395, -64.7921");

  const sent = saveRequest(page);
  await page.getByRole("button", { name: "Save location" }).click();
  expect((await sent).changes).toEqual([
    { op: "head_office", address: "1 Harbour Road, Cruz Bay", latitude: 18.3395, longitude: -64.7921 },
  ]);
  await page.reload();
  await expect(pins(page).getByRole("button", { name: /Headquarters/ })).toContainText("18.3395, -64.7921");
});

test("a second 'Where it is' pin for the same villa is refused before anything is saved", async ({ page, request }) => {
  await openLocationsSample(page, request, "Villa Sample stay");
  await page.getByRole("button", { name: "Add a guest pin" }).click();
  await panel(page).getByLabel("Role").selectOption("where");
  await panel(page).getByLabel("Latitude, Longitude").fill("18.35, -64.76");
  await expect(page.getByRole("alert").filter({ hasText: "Only one pin can be where Villa Sample is." })).toBeVisible();
  await expect(page.getByRole("button", { name: "Save location" })).toBeDisabled();
});

test("the coordinate box accepts a pair and says clearly what is wrong with anything else", async ({ page, request }) => {
  await openLocationsSample(page, request, "Villa Sample stay");
  await selectPin(page, "Headquarters");
  const box = panel(page).getByLabel("Latitude, Longitude");

  await box.fill("18.33, -64.79");
  await expect(page.getByRole("alert")).toHaveCount(0);
  await expect(pins(page).getByRole("button", { name: /Headquarters/ })).toContainText("18.33, -64.79");

  await box.fill("18.33 -64.79");
  await expect(page.getByRole("alert")).toHaveCount(0);

  await box.fill("eighteen, -64");
  await expect(page.getByRole("alert")).toContainText("Type two numbers, latitude then longitude");
  await box.fill("95, 0");
  await expect(page.getByRole("alert")).toContainText("Latitude must be between -90 and 90.");
  await box.fill("18, 200");
  await expect(page.getByRole("alert")).toContainText("Longitude must be between -180 and 180.");
  await expect(page.getByRole("button", { name: "Save location" })).toBeDisabled();
});

test("Reset moves a pin back to the spot the imported file gave it", async ({ page, request }) => {
  await openLocationsSample(page, request, "Villa Sample stay");
  await selectPin(page, "Where it is");
  const box = panel(page).getByLabel("Latitude, Longitude");
  await expect(box).toHaveValue("18.352, -64.761");
  await expect(page.getByRole("region", { name: "Map: Locations" }).getByText("Imported spot")).toHaveCount(0);
  await box.fill("18.5, -64.5");
  await expect(page.getByRole("button", { name: "Reset" })).toBeEnabled();
  await expect(page.getByRole("region", { name: "Map: Locations" }).getByText("Imported spot")).toBeVisible();
  await page.getByRole("button", { name: "Reset" }).click();
  await expect(box).toHaveValue("18.352, -64.761");
  await expect(page.getByRole("button", { name: "Reset" })).toBeDisabled();
  await expect(page.getByText("No unsaved changes")).toBeVisible();
});

test("a 'Where it is' pin saves to the villa's own location", async ({ page, request }) => {
  await openLocationsSample(page, request, "Villa Sample stay");
  await selectPin(page, "Where it is");
  await panel(page).getByLabel("Latitude, Longitude").fill("18.36, -64.75");
  const sent = saveRequest(page);
  await page.getByRole("button", { name: "Save location" }).click();
  const body = await sent;
  expect(body.changes).toEqual([
    expect.objectContaining({ op: "resource", address: "North Shore Road 12", latitude: 18.36, longitude: -64.75 }),
  ]);
  expect(body.changes[0]).toHaveProperty("resource_id");
  await page.reload();
  await expect(pins(page).getByRole("button", { name: /Where it is/ })).toContainText("18.36, -64.75");
});

test("Zoom to pin needs a selected pin; Zoom to all is always there", async ({ page, request }) => {
  await openLocationsSample(page, request, "Villa Sample stay");
  await expect(page.getByRole("button", { name: "Zoom to pin" })).toBeDisabled();
  await expect(page.getByRole("button", { name: "Zoom to all" })).toBeEnabled();
  await selectPin(page, "Headquarters");
  await expect(page.getByRole("button", { name: "Zoom to pin" })).toBeEnabled();
  await page.getByRole("button", { name: "Zoom to pin" }).click();
  await page.getByRole("button", { name: "Zoom to all" }).click();
  await expect(page.getByRole("region", { name: "Map: Locations" }).locator(".mapboxgl-canvas")).toBeVisible();
});

test("a click on the map moves the selected pin, and Drop pin here puts it at the centre", async ({ page, request }) => {
  await openLocationsSample(page, request, "Villa Sample stay");
  const box = panel(page).getByLabel("Latitude, Longitude");
  await selectPin(page, "Headquarters");
  const before = await box.inputValue();

  await page.getByRole("region", { name: "Map: Locations" }).click({ position: { x: 560, y: 180 } });
  await expect(box).not.toHaveValue(before);
  const clicked = await box.inputValue();

  await page.getByRole("button", { name: "Drop pin here" }).click();
  await expect(box).not.toHaveValue(clicked);
});

test("leaving the page with unsaved location changes asks first, and staying keeps the changes", async ({ page, request }) => {
  await openLocationsSample(page, request, "Villa Sample stay");
  await selectPin(page, "Headquarters");
  await panel(page).getByLabel("Latitude, Longitude").fill("18.5, -64.5");
  await expect(page.getByText("Unsaved changes")).toBeVisible();

  page.once("dialog", (dialog) => {
    expect(dialog.message()).toContain("not saved");
    void dialog.dismiss();
  });
  await page.getByRole("button", { name: "Back", exact: true }).click();
  await expect(pins(page)).toBeVisible();
  await expect(panel(page).getByLabel("Latitude, Longitude")).toHaveValue("18.5, -64.5");

  page.once("dialog", (dialog) => void dialog.accept());
  await page.getByRole("button", { name: "Back", exact: true }).click();
  await expect(pins(page)).toHaveCount(0);
});

test("a guest point more than 50 km from the villa is questioned, and a near one is not", async ({ page, request }) => {
  await openLocationsSample(page, request, "Villa Sample stay");
  await page.getByRole("button", { name: "Add a guest pin" }).click();
  await panel(page).getByLabel("Latitude, Longitude").fill("18.9, -64.0");
  await expect(page.getByRole("status").filter({ hasText: "km from Villa Sample. Is that right?" })).toContainText(
    "The meeting point is",
  );

  await panel(page).getByLabel("Latitude, Longitude").fill("18.36, -64.76");
  await expect(page.getByRole("status").filter({ hasText: "km from Villa Sample" })).toHaveCount(0);
});

test("Street and Satellite switch the map style, and Satellite asks for the satellite style", async ({ page, request }) => {
  await openLocationsSample(page, request, "Villa Sample stay");
  const satellite = page.waitForRequest((r) => r.url().includes("satellite-streets-v12"));
  await page.getByRole("button", { name: "Satellite" }).click();
  await expect(page.getByRole("button", { name: "Satellite" })).toHaveAttribute("aria-pressed", "true");
  await satellite;
});

test("the map search, with results from the mocked lookup, moves the selected pin", async ({ page, request }) => {
  // The lookup is answered here, so no test reaches the real OpenStreetMap service.
  await page.route("**/api/geocode**", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        results: [{ name: "North Shore Road 12, Cruz Bay", latitude: 18.3541, longitude: -64.7622 }],
        cached: false,
        attribution: "test",
      }),
    }),
  );
  await openLocationsSample(page, request, "Villa Sample stay");
  await selectPin(page, "Headquarters");
  const map = page.getByRole("region", { name: "Map: Locations" });
  await map.getByRole("textbox").fill("North Shore Road 12");
  await map.getByRole("button", { name: "Search", exact: true }).click();
  await map.getByRole("button", { name: "Use: North Shore Road 12, Cruz Bay" }).click();
  await expect(panel(page).getByLabel("Latitude, Longitude")).toHaveValue("18.3541, -64.7622");
});

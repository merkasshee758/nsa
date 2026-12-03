import { expect, test, type Page } from "@playwright/test";
import { openLocationsSample } from "./helpers";
import { stopMapbox } from "./map-helpers";

test.beforeEach(async ({ context }) => stopMapbox(context));

const map = (page: Page) => page.getByRole("region", { name: "Map: Locations" });

test("the map shows a labelled pin for each place when a token is set", async ({ page, request }) => {
  await openLocationsSample(page, request, "Villa Sample stay");
  await expect(map(page).locator(".mapboxgl-canvas")).toBeVisible();
  await expect(map(page).locator(".mapboxgl-marker")).toHaveCount(2);
  await expect(map(page).getByText("Headquarters", { exact: true })).toBeVisible();
  await expect(map(page).getByText("Where it is: Villa Sample", { exact: true })).toBeVisible();
});

test("dragging a pin does not save; Save location saves the new spot, and it survives a reload", async ({ page, request }) => {
  await openLocationsSample(page, request, "Villa Sample stay");
  // Select the headquarters pin first: only the selected pin can be dragged.
  await map(page).getByText("Headquarters", { exact: true }).click();
  const box = page.getByLabel("Latitude, Longitude");
  await expect(box).toHaveValue("18.334, -64.795");

  // The map eases to its view after each change; wait until the pin stops moving before grabbing it.
  const pin = map(page).locator(".mapboxgl-marker").first();
  let at = (await pin.boundingBox())!;
  for (let i = 0; i < 20; i++) {
    await page.waitForTimeout(150);
    const again = (await pin.boundingBox())!;
    if (again.x === at.x && again.y === at.y) break;
    at = again;
  }
  const x = at.x + at.width / 2;
  const y = at.y + at.height / 2;
  let saved = false;
  page.on("request", (r) => {
    if (r.method() === "POST" && r.url().includes("/locations/save")) saved = true;
  });
  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(x + 60, y + 40, { steps: 12 });
  await page.mouse.up();
  await expect(page.getByText("Unsaved changes")).toBeVisible();
  await expect(box).not.toHaveValue("18.334, -64.795");
  const moved = await box.inputValue();
  expect(saved).toBe(false);

  const sent = page.waitForResponse((r) => r.request().method() === "POST" && r.url().includes("/locations/save"));
  await page.getByRole("button", { name: "Save location" }).click();
  expect((await sent).ok()).toBeTruthy();

  await page.reload();
  await map(page).getByText("Headquarters", { exact: true }).click();
  await expect(page.getByLabel("Latitude, Longitude")).toHaveValue(moved);
});

test("the map uses the dark style in dark mode, from the sidebar switch", async ({ page, request }) => {
  await openLocationsSample(page, request, "Villa Sample stay");
  await expect(map(page).locator(".mapboxgl-canvas")).toBeVisible();
  const dark = page.waitForRequest((r) => r.url().includes("/styles/") && r.url().includes("dark-v11"));
  await page.getByRole("button", { name: "Dark mode" }).click();
  await dark;
});

test("the map search can be minimised, stays minimised after a reload, and the round button opens it again", async ({ page, request }) => {
  await openLocationsSample(page, request, "Villa Sample stay");
  const map = page.getByRole("region", { name: "Map: Locations" });
  await map.getByRole("button", { name: "Minimise search" }).click();
  await expect(map.getByRole("textbox")).toHaveCount(0);
  await expect(map.getByRole("button", { name: "Open map search" })).toBeFocused();

  await page.reload();
  await expect(page.getByRole("region", { name: "Map: Locations" }).getByRole("button", { name: "Open map search" })).toBeVisible();
  await expect(page.getByRole("region", { name: "Map: Locations" }).getByRole("textbox")).toHaveCount(0);

  await page.getByRole("region", { name: "Map: Locations" }).getByRole("button", { name: "Open map search" }).click();
  await expect(page.getByRole("region", { name: "Map: Locations" }).getByRole("textbox")).toBeFocused();
  expect(await page.evaluate(() => window.localStorage.getItem("nsa.mapSearch"))).toBe("open");
});

test("the open search box, with a full list of results, does not cover the map's own controls", async ({ page, request }) => {
  await page.route("**/api/geocode**", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        results: Array.from({ length: 8 }, (_, i) => ({
          name: `Result number ${i + 1}, Cruz Bay, Virgin Islands`,
          latitude: 18.33 + i / 1000,
          longitude: -64.79,
        })),
        cached: false,
        attribution: "test",
      }),
    }),
  );
  await openLocationsSample(page, request, "Villa Sample stay");
  const map = page.getByRole("region", { name: "Map: Locations" });
  await map.getByRole("textbox").fill("Cruz Bay");
  await map.getByRole("button", { name: "Search", exact: true }).click();
  await expect(map.getByRole("button", { name: /Use: Result number 8/ })).toBeVisible();

  const search = (await map.locator("form").boundingBox())!;
  for (const control of [".mapboxgl-ctrl-top-right", ".mapboxgl-ctrl-bottom-left", ".mapboxgl-ctrl-bottom-right"]) {
    const box = await map.locator(control).boundingBox();
    expect(box, `${control} is on the map`).not.toBeNull();
    const overlap = !(search.x + search.width <= box!.x || box!.x + box!.width <= search.x ||
      search.y + search.height <= box!.y || box!.y + box!.height <= search.y);
    expect(overlap, `the search box covers ${control}`).toBeFalsy();
  }
  await expect(map.getByRole("button", { name: "Zoom in" })).toBeVisible();
});

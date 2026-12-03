import { expect, test } from "@playwright/test";
import { openLocationsSample } from "./helpers";

// This file runs against the front end started with no Mapbox token (port 5175).
test.use({ baseURL: "http://127.0.0.1:5175" });

test("without a Mapbox token the map area says why, and the coordinate boxes still work", async ({ page, request }) => {
  await openLocationsSample(page, request, "Villa Sample stay");
  await expect(page.getByRole("status").filter({ hasText: "no Mapbox token is set" }).first()).toBeVisible();
  await expect(page.locator(".mapboxgl-canvas")).toHaveCount(0);
  await expect(page.getByRole("region", { name: "Map: Locations" })).toHaveCount(0);
  await page.getByRole("list", { name: "Pins" }).getByRole("button", { name: /Headquarters/ }).click();
  await expect(page.getByLabel("Latitude, Longitude")).toHaveValue("18.334, -64.795");
});

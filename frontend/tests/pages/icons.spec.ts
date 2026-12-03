import { expect, test, type APIRequestContext } from "@playwright/test";
import { iconFor, typeText } from "../../src/pages/icons";

// The icon is chosen from the category first. Villas, car rentals and boats are the three checked here.
test("a villa stay gets the house icon and reads Villa (stay)", () => {
  expect(iconFor({ category: "stay", listingType: "rental", dwelling: "villa" })).toBe("house");
  expect(typeText({ category: "stay", listingType: "rental", dwelling: "villa" })).toBe("Villa (stay)");
});

test("a car rental gets the car icon, and a boat rental gets the boat icon", () => {
  expect(iconFor({ category: "rides", listingType: "vehicle-rental" })).toBe("car");
  expect(iconFor({ category: "rides", listingType: "taxi" })).toBe("car");
  expect(iconFor({ category: "rides", listingType: "vessel-rental" })).toBe("boat");
  expect(iconFor({ category: "rides", listingType: "water-taxi" })).toBe("boat");
});

test("other categories get their own icon, and nothing rides on a word in the name", () => {
  expect(iconFor({ category: "eats", listingType: "restaurant" })).toBe("plate");
  expect(iconFor({ category: "activities", listingType: "tour" })).toBe("compass");
  expect(iconFor({ category: "events", listingType: "event" })).toBe("ticket");
  expect(iconFor({ category: "services", listingType: "concierge" })).toBe("bell");
  expect(iconFor({ category: null, listingType: null })).toBe("tag");
});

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

test("the workspace offers to mark a stay with Villa in its name as a villa, and undoes it", async ({ page, request }) => {
  const workspace = await importVillas(request);
  const bay = workspace.listings.find((l) => l.name === "Bay House")!;
  await request.patch(`${API}/api/listings/${bay.id}`, { data: { name: "Sunset Villa" } });

  await page.goto(`/#/workspace/${workspace.id}`);
  const panel = page.getByTestId("villa-panel");
  await expect(panel.getByText("Mark it as a villa?")).toBeVisible();
  await panel.getByRole("button", { name: "Mark as a villa" }).click();
  await expect(page.getByText("Marked 1 listing as a villa.")).toBeVisible();
  await expect(page.getByText("Villa (stay)")).toBeVisible();

  await panel.getByRole("button", { name: "Undo" }).click();
  await expect(page.getByText("Undone: those listings are no longer marked as villas.")).toBeVisible();
  await expect(page.getByText("Villa (stay)")).toHaveCount(0);
});


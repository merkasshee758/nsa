import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

// The app shell stays put: the sidebar and the page header never move, and the page itself never scrolls.
// Only inner areas (the main column, the right panels, lists, pop-up windows) may scroll.
const API = "http://127.0.0.1:8011";
const FIXTURE = "../tests/fixtures/villas-sample.json";

test.use({ viewport: { width: 1440, height: 900 } });

async function importVillas(request: APIRequestContext): Promise<{ listingId: number; workspaceId: number }> {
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
    listings: { id: number; name: string }[];
  }[];
  const workspace = workspaces.find((w) => w.name === "Ultimate villas sample")!;
  return { workspaceId: workspace.id, listingId: workspace.listings.find((l) => l.name === "Bay House")!.id };
}

// The page itself must fit the screen, and the mouse wheel must not move it.
async function expectPageFixed(page: Page, where: string) {
  await expect(page.locator("main")).not.toBeEmpty();
  await page.waitForTimeout(300);
  const fit = await page.evaluate(() => ({ page: document.documentElement.scrollHeight, screen: window.innerHeight }));
  expect(fit.page, `${where}: the page is taller than the screen`).toBeLessThanOrEqual(fit.screen);
  await page.mouse.move(900, 500);
  await page.mouse.wheel(0, 600);
  await page.waitForTimeout(100);
  expect(await page.evaluate(() => window.scrollY), `${where}: the page scrolled`).toBe(0);
}

test("every page and listing section fits the screen, and the page itself does not scroll", async ({ page, request }) => {
  const { listingId, workspaceId } = await importVillas(request);
  const sections = ["basics", "photos", "pricing", "availability", "rooms", "locations", "policies", "people"];
  const routes: [string, string][] = [
    ["#/", "workspaces"],
    [`#/workspace/${workspaceId}`, "workspace"],
    ["#/import", "import"],
    ["#/prices", "price check"],
    ["#/log", "activity log"],
    ["#/settings", "settings"],
    ["#/style-guide", "style guide"],
    [`#/season-dates/${workspaceId}`, "season dates"],
    [`#/listing/${listingId}`, "listing dashboard"],
    ...sections.map((s): [string, string] => [`#/listing/${listingId}/${s}`, `listing ${s}`]),
  ];
  for (const [hash, name] of routes) {
    await page.goto(`/${hash}`);
    await expectPageFixed(page, name);
  }
});

test("a long page scrolls in its main column while the sidebar and header stay where they are", async ({ page }) => {
  await page.goto("/#/style-guide");
  await expect(page.getByTestId("style-guide")).toBeVisible();
  const main = page.locator("main");
  const before = await page.locator("aside").first().boundingBox();
  const heading = page.getByRole("heading", { name: "Style guide", exact: true });
  const headingBefore = await heading.boundingBox();
  const { overflows } = await main.evaluate((el) => ({ overflows: el.scrollHeight > el.clientHeight }));
  expect(overflows).toBeTruthy();
  await page.mouse.move(900, 500);
  await page.mouse.wheel(0, 600);
  await expect.poll(() => main.evaluate((el) => el.scrollTop)).toBeGreaterThan(0);
  expect(await page.evaluate(() => window.scrollY)).toBe(0);
  expect(await page.locator("aside").first().boundingBox()).toEqual(before);
  // The page header stays put while the content scrolls under it.
  expect((await heading.boundingBox())!.y).toBeCloseTo(headingBefore!.y, 0);
});

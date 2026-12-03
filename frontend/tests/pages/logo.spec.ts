import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import path from "node:path";

// The NSA Task Force logo: it shows in the sidebar on every main page, in light and dark mode, its image files load,
// the browser tab icon is set, and clicking it goes to the Workspaces (home) page.
const API = "http://127.0.0.1:8011";
const FIXTURE = "../tests/fixtures/villas-sample.json";
const OUT = path.resolve(process.cwd(), "../reference/screens");

test.use({ viewport: { width: 1440, height: 900 } });

async function listingId(request: APIRequestContext): Promise<number> {
  const started = await request.post(`${API}/api/imports`, { data: { path: FIXTURE } });
  const { import_id } = (await started.json()) as { import_id: number };
  let state = "running";
  for (let attempt = 0; attempt < 240 && (state === "running" || state === "queued"); attempt++) {
    state = ((await (await request.get(`${API}/api/imports/${import_id}`)).json()) as { state: string }).state;
    if (state === "running" || state === "queued") await new Promise((done) => setTimeout(done, 250));
  }
  const workspaces = (await (await request.get(`${API}/api/imports/${import_id}/workspaces`)).json()) as {
    name: string;
    listings: { id: number; name: string }[];
  }[];
  return workspaces.find((w) => w.name === "Ultimate villas sample")!.listings.find((l) => l.name === "Bay House")!.id;
}

async function expectLogoLoads(page: Page, where: string) {
  const logo = page.getByRole("img", { name: "NSA Task Force logo" });
  await expect(logo, `${where}: logo is shown`).toBeVisible();
  const loaded = await logo.evaluate((img: HTMLImageElement) => img.complete && img.naturalWidth > 0);
  expect(loaded, `${where}: logo image did not load`).toBeTruthy();
}

test("the logo shows in the sidebar on every main page, in light and dark mode", async ({ page, request }) => {
  const id = await listingId(request);
  const pages = ["#/", "#/import", "#/prices", "#/log", "#/settings", "#/style-guide", `#/listing/${id}`];
  for (const hash of pages) {
    await page.goto(`/${hash}`);
    await expectLogoLoads(page, `${hash} in light mode`);
  }
  await page.goto("/#/settings");
  await page.getByRole("button", { name: "Dark mode" }).click();
  for (const hash of pages) {
    await page.goto(`/${hash}`);
    await expectLogoLoads(page, `${hash} in dark mode`);
  }
});

test("the browser tab icon is set, and its image files load", async ({ page }) => {
  await page.goto("/#/");
  const hrefs = await page.locator('head link[rel~="icon"], head link[rel="apple-touch-icon"]').evaluateAll((links) =>
    links.map((link) => link.getAttribute("href")!),
  );
  expect(hrefs.length).toBeGreaterThanOrEqual(4);
  for (const href of hrefs) {
    const response = await page.request.get(href);
    expect(response.status(), `${href} did not load`).toBe(200);
    expect(response.headers()["content-type"]).toContain("image/png");
  }
  // The 16 px icon: the browser's own record of the link is the one the page asked for.
  expect(hrefs).toContain("/brand/favicon-16.png");
  expect(hrefs).toContain("/brand/apple-touch-icon.png");
});

test("clicking the logo goes to the Workspaces home page", async ({ page }) => {
  await page.goto("/#/settings");
  await page.getByRole("img", { name: "NSA Task Force logo" }).click();
  await expect(page).toHaveURL(/#\/$/);
  await expect(page.getByRole("heading", { name: "Workspaces", exact: true })).toBeVisible();
});

test("save the sidebar in light and dark mode at 1440 px", async ({ page }) => {
  await page.goto("/#/");
  await expectLogoLoads(page, "light sidebar");
  await page.locator("aside").first().screenshot({ path: path.join(OUT, "sidebar-light-1440.png") });
  await page.getByRole("button", { name: "Dark mode" }).click();
  await expectLogoLoads(page, "dark sidebar");
  await page.locator("aside").first().screenshot({ path: path.join(OUT, "sidebar-dark-1440.png") });
});

import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import path from "node:path";

// Light and dark colours. Every page is checked in both: the text contrast is measured from the colours the
// page actually paints (the glass is blended over the page colour), and each page is also saved at 1440 px.
const API = "http://127.0.0.1:8011";
const FIXTURE = "../tests/fixtures/villas-sample.json";
const OUT = path.resolve(process.cwd(), "../reference/screens");

async function importVillas(request: APIRequestContext) {
  const started = await request.post(`${API}/api/imports`, { data: { path: FIXTURE } });
  expect(started.ok()).toBeTruthy();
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

// Sets the saved choice before the app starts, so the first paint already uses it.
async function setSavedTheme(page: Page, choice: "light" | "dark") {
  await page.addInitScript((value) => window.localStorage.setItem("nsa.theme", value), choice);
}

// Text that is too faint for its background, measured in the browser. WCAG AA: 4.5:1 for text, 3:1 for large text.
async function faintText(page: Page): Promise<string[]> {
  return page.evaluate(() => {
    const parse = (value: string): [number, number, number, number] => {
      const m = value.match(/rgba?\(([^)]+)\)/);
      if (!m) return [0, 0, 0, 0];
      const parts = m[1].split(/[ ,/]+/).filter(Boolean).map(Number);
      return [parts[0], parts[1], parts[2], parts.length > 3 ? parts[3] : 1];
    };
    const over = (top: [number, number, number, number], below: [number, number, number]): [number, number, number] => [
      top[0] * top[3] + below[0] * (1 - top[3]),
      top[1] * top[3] + below[1] * (1 - top[3]),
      top[2] * top[3] + below[2] * (1 - top[3]),
    ];
    const luminance = (rgb: [number, number, number]) => {
      const lin = rgb.map((v) => {
        const c = v / 255;
        return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
      });
      return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2];
    };
    const hexToRgb = (hex: string): [number, number, number] => {
      const h = hex.trim().replace("#", "");
      return [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)];
    };
    const pageBase = hexToRgb(getComputedStyle(document.documentElement).getPropertyValue("--color-page-b"));
    const background = (el: Element | null): [number, number, number] => {
      // Collect the translucent layers from the element up to the page, then paint them from the bottom.
      const layers: [number, number, number, number][] = [];
      for (let node: Element | null = el; node; node = node.parentElement) {
        const color = parse(getComputedStyle(node).backgroundColor);
        if (color[3] > 0) layers.push(color);
        if (color[3] >= 1) break;
      }
      let result: [number, number, number] = pageBase;
      for (let i = layers.length - 1; i >= 0; i--) result = over(layers[i], result);
      return result;
    };
    const failures: string[] = [];
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    const seen = new Set<Element>();
    while (walker.nextNode()) {
      const node = walker.currentNode as Text;
      const text = (node.textContent ?? "").trim();
      const el = node.parentElement;
      if (!el || text === "" || seen.has(el)) continue;
      seen.add(el);
      const style = getComputedStyle(el);
      if (style.visibility === "hidden" || style.display === "none" || Number(style.opacity) === 0) continue;
      if (el.closest("[disabled], [aria-disabled='true'], dialog:not([open])")) continue;
      const ink = parse(style.color);
      const fg = over([ink[0], ink[1], ink[2], ink[3]], background(el));
      const bg = background(el);
      const [hi, lo] = [luminance(fg), luminance(bg)].sort((a, b) => b - a);
      const ratio = (hi + 0.05) / (lo + 0.05);
      const size = parseFloat(style.fontSize);
      const bold = Number(style.fontWeight) >= 700;
      const needed = size >= 24 || (bold && size >= 18.66) ? 3 : 4.5;
      if (ratio < needed) failures.push(`${ratio.toFixed(2)} < ${needed}: "${text.slice(0, 50)}"`);
    }
    return failures;
  });
}

async function pagesFor(request: APIRequestContext): Promise<{ name: string; url: string }[]> {
  const ws = await importVillas(request);
  const bay = ws.listings.find((l) => l.name === "Bay House")!;
  return [
    { name: "workspaces", url: "/#/" },
    { name: "import", url: "/#/import" },
    { name: "price-check", url: `/#/prices/${ws.id}` },
    { name: "activity-log", url: "/#/log" },
    { name: "settings", url: "/#/settings" },
    { name: "style-guide", url: "/#/style-guide" },
    { name: "workspace", url: `/#/workspace/${ws.id}` },
    { name: "dashboard", url: `/#/listing/${bay.id}` },
    { name: "calendar", url: `/#/listing/${bay.id}/pricing` },
    { name: "spaces", url: `/#/listing/${bay.id}/rooms` },
    { name: "policies", url: `/#/listing/${bay.id}/policies` },
    { name: "links", url: `/#/listing/${bay.id}/links` },
  ];
}

for (const choice of ["light", "dark"] as const) {
  test(`every page has readable text in the ${choice} colours`, async ({ page, request }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await setSavedTheme(page, choice);
    const problems: string[] = [];
    for (const target of await pagesFor(request)) {
      await page.goto(target.url);
      await expect(page.getByRole("heading").first()).toBeVisible();
      await page.waitForTimeout(300);
      const found = await faintText(page);
      for (const f of found) problems.push(`${target.name}: ${f}`);
      // The pop-up windows are checked open, too.
      if (target.name === "dashboard" || target.name === "workspace") {
        const rows = target.name === "dashboard"
          ? ["What is still missing, and how the score works", "History"]
          : ["Identity history"];
        for (const row of rows) {
          await page.getByText(row, { exact: true }).locator("xpath=../..").getByRole("button", { name: "Open", exact: true }).click();
          await expect(page.locator("dialog[open]")).toBeVisible();
          for (const f of await faintText(page)) problems.push(`${target.name} (${row}): ${f}`);
          await page.keyboard.press("Escape");
          await expect(page.locator("dialog[open]")).toHaveCount(0);
        }
      }
    }
    expect(problems).toEqual([]);
  });
}

test("the saved choice is used, and Follow my computer uses the computer's setting", async ({ browser, request }) => {
  const context = await browser.newContext({ baseURL: test.info().project.use.baseURL, colorScheme: "dark" });
  const page = await context.newPage();
  await page.goto("/#/settings");
  await page.getByRole("radio", { name: "Follow my computer" }).click();
  await expect(page.locator("html")).toHaveClass(/dark/);
  await page.getByRole("radio", { name: "Light" }).click();
  await expect(page.locator("html")).not.toHaveClass(/dark/);
  await page.reload();
  await expect(page.getByRole("radio", { name: "Light" })).toHaveAttribute("aria-checked", "true");
  await expect(page.locator("html")).not.toHaveClass(/dark/);
  await context.close();
});

// The sun and moon switch in the sidebar sets the same choice as Settings, on every page.
test("the sidebar sun and moon switch changes the mode and Settings shows the same choice", async ({ browser }) => {
  const context = await browser.newContext({ baseURL: test.info().project.use.baseURL, colorScheme: "light" });
  const page = await context.newPage();
  await page.goto("/#/");
  await expect(page.locator("html")).not.toHaveClass(/dark/);
  await page.getByRole("button", { name: "Dark mode" }).click();
  await expect(page.locator("html")).toHaveClass(/dark/);
  await expect(page.getByRole("button", { name: "Dark mode" })).toHaveAttribute("aria-pressed", "true");
  await expect.poll(() => page.evaluate(() => window.localStorage.getItem("nsa.theme"))).toBe("dark");
  await page.goto("/#/settings");
  await expect(page.getByRole("radio", { name: "Dark" })).toHaveAttribute("aria-checked", "true");
  await page.getByRole("button", { name: "Light mode" }).click();
  await expect(page.locator("html")).not.toHaveClass(/dark/);
  await context.close();
});

// Saves the dashboard and the calendar in dark colours, for the review.
test("save the dark dashboard and calendar at 1440 by 900", async ({ browser, request }) => {
  const ws = await importVillas(request);
  const bay = ws.listings.find((l) => l.name === "Bay House")!;
  const context = await browser.newContext({
    baseURL: test.info().project.use.baseURL,
    viewport: { width: 1440, height: 900 },
  });
  await context.addInitScript(() => window.localStorage.setItem("nsa.theme", "dark"));
  const page = await context.newPage();
  await page.goto(`/#/listing/${bay.id}`);
  await expect(page.getByTestId("tile-links")).toBeVisible();
  await page.waitForTimeout(300);
  await page.screenshot({ path: path.join(OUT, "dashboard-dark-1440x900.png") });
  await page.getByText("What is still missing, and how the score works", { exact: true }).locator("xpath=../..").getByRole("button", { name: "Open", exact: true }).click();
  await expect(page.getByTestId("missing-popup")).toBeVisible();
  await page.waitForTimeout(200);
  await page.screenshot({ path: path.join(OUT, "missing-popup-dark-1440x900.png") });
  await page.keyboard.press("Escape");
  await page.goto(`/#/listing/${bay.id}/pricing`);
  await expect(page.getByTestId("calendar")).toBeVisible();
  await page.waitForTimeout(300);
  await page.screenshot({ path: path.join(OUT, "calendar-dark-1440x900.png") });
  await context.close();
});

import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

// The design review's rules, checked on the three screens it covers: the dashboard, the calendar and Spaces.
// Headings never skip a level, and every button, select and tick box is at least 24 by 24 px (WCAG 2.2 AA).
const API = "http://127.0.0.1:8011";
const FIXTURE = "../tests/fixtures/villas-sample.json";

async function bayHouse(request: APIRequestContext): Promise<number> {
  const started = await request.post(`${API}/api/imports`, { data: { path: FIXTURE } });
  expect(started.ok()).toBeTruthy();
  const { import_id } = (await started.json()) as { import_id: number };
  let state = "running";
  for (let attempt = 0; attempt < 240 && (state === "running" || state === "queued"); attempt++) {
    state = ((await (await request.get(`${API}/api/imports/${import_id}`)).json()) as { state: string }).state;
    if ((state === "running" || state === "queued")) await new Promise((done) => setTimeout(done, 250));
  }
  const workspaces = (await (await request.get(`${API}/api/imports/${import_id}/workspaces`)).json()) as {
    name: string;
    listings: { id: number; name: string }[];
  }[];
  return workspaces.find((w) => w.name === "Ultimate villas sample")!.listings.find((l) => l.name === "Bay House")!.id;
}

async function headingSkips(page: Page): Promise<string[]> {
  return page.evaluate(() => {
    const levels = Array.from(document.querySelectorAll("h1, h2, h3, h4, h5, h6")).map((h) => ({
      level: Number(h.tagName[1]),
      text: (h.textContent ?? "").trim().slice(0, 40),
    }));
    const problems: string[] = [];
    let previous = 0;
    for (const h of levels) {
      if (previous > 0 && h.level > previous + 1) problems.push(`h${h.level} "${h.text}" follows h${previous}`);
      previous = h.level;
    }
    return problems;
  });
}

async function smallTargets(page: Page): Promise<string[]> {
  return page.evaluate(() => {
    const small: string[] = [];
    const controls = document.querySelectorAll<HTMLElement>("button, select, input:not([type=hidden])");
    controls.forEach((el) => {
      if (el.offsetParent === null) return; // hidden
      // A tick box or radio inside a label is judged by the label, which is what people click.
      const target = el.tagName === "INPUT" && (el as HTMLInputElement).type !== "text" ? el.closest("label") ?? el : el;
      const box = target.getBoundingClientRect();
      if (box.width < 24 || box.height < 24) {
        small.push(`${el.tagName.toLowerCase()} "${(el.textContent || el.getAttribute("aria-label") || el.getAttribute("name") || "").trim().slice(0, 30)}" ${Math.round(box.width)}×${Math.round(box.height)}`);
      }
    });
    return small;
  });
}

test("the dashboard passes the heading and target rules at 1440 by 900", async ({ page, request }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const id = await bayHouse(request);
  await page.goto(`/#/listing/${id}`);
  await expect(page.getByTestId("tile-pricing")).toBeVisible();
  expect(await headingSkips(page)).toEqual([]);
  expect(await smallTargets(page)).toEqual([]);
});

test("the calendar passes the heading and target rules at 1440 by 900", async ({ page, request }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const id = await bayHouse(request);
  await page.goto(`/#/listing/${id}/pricing`);
  await expect(page.getByTestId("calendar")).toBeVisible();
  expect(await headingSkips(page)).toEqual([]);
  expect(await smallTargets(page)).toEqual([]);
});

test("Spaces passes the heading and target rules at 1440 by 900", async ({ page, request }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const id = await bayHouse(request);
  await page.goto(`/#/listing/${id}/rooms`);
  await expect(page.getByRole("button", { name: "Back", exact: true })).toBeVisible();
  expect(await headingSkips(page)).toEqual([]);
  expect(await smallTargets(page)).toEqual([]);
});

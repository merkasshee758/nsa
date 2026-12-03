import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import { openSettingsRow, setDefaultPrice } from "./helpers";

// Each test imports its own copy of the dashboard fixture and works only inside that workspace.
const API = "http://127.0.0.1:8011";
const FIXTURE = "../tests/fixtures/dashboard-sample.json";

interface Imported {
  id: number;
  name: string;
  listings: { id: number; name: string }[];
}

async function importSample(request: APIRequestContext): Promise<Imported> {
  const started = await request.post(`${API}/api/imports`, { data: { path: FIXTURE } });
  expect(started.ok()).toBeTruthy();
  const { import_id } = (await started.json()) as { import_id: number };
  let state = "running";
  for (let attempt = 0; attempt < 240 && (state === "running" || state === "queued"); attempt++) {
    state = ((await (await request.get(`${API}/api/imports/${import_id}`)).json()) as { state: string }).state;
    if ((state === "running" || state === "queued")) await new Promise((done) => setTimeout(done, 250));
  }
  expect(state).toBe("done");
  const workspaces = (await (await request.get(`${API}/api/imports/${import_id}/workspaces`)).json()) as Imported[];
  const workspace = workspaces.find((w) => w.name === "Dashboard sample");
  expect(workspace).toBeTruthy();
  return workspace!;
}

function villa(workspace: Imported): number {
  return workspace.listings.find((l) => l.name === "Dashboard Villa")!.id;
}

// The main number on a tile: "3 of 10" or "17 rates" → 3 or 17.
async function tileNumber(page: Page, id: string): Promise<number> {
  const text = (await page.getByTestId(`tile-${id}-count`).innerText()).trim();
  const match = /^(\d+)/.exec(text);
  expect(match, `tile ${id} shows "${text}"`).not.toBeNull();
  return Number(match![1]);
}

test("the dashboard shows the score ring, the seven tiles and the next thing to do", async ({ page, request }) => {
  const workspace = await importSample(request);
  await page.goto(`/#/listing/${villa(workspace)}`);
  await expect(page.getByRole("heading", { name: "Dashboard Villa", exact: true })).toBeVisible();
  await expect(page.getByRole("img", { name: /^Score / })).toBeVisible();
  for (const id of ["basics", "photos", "pricing", "rooms", "locations", "policies", "people", "links"]) {
    await expect(page.getByTestId(`tile-${id}`)).toBeVisible();
  }
  await expect(page.getByTestId("required-count")).toContainText("required items missing");
  await expect(page.getByTestId("next-to-do")).not.toHaveText("");
  // The policy is linked, so the Policies tile is not missing.
  await expect(page.getByTestId("tile-policies-status")).not.toHaveText("Missing");
});

test("Calendar and rates opens full screen; a default price updates the ring and the tile after going back", async ({ page, request }) => {
  const workspace = await importSample(request);
  const id = villa(workspace);
  await page.goto(`/#/listing/${id}`);
  const before = await tileNumber(page, "pricing");
  const scoreBefore = Number((await page.getByRole("img", { name: /^Score / }).getAttribute("aria-label"))!.match(/(\d+)%/)![1]);

  await page.getByTestId("tile-pricing").click();
  await expect(page.getByRole("heading", { name: "Calendar and rates", exact: true }).first()).toBeVisible();
  // Only the calendar and pricing tools are on this screen.
  await expect(page.getByRole("heading", { name: "Policies", exact: true })).toHaveCount(0);
  await expect(page.getByTestId("calendar")).toBeVisible();

  await openSettingsRow(page, "Price details");
  await setDefaultPrice(page, "400");
  await expect(page.getByText("Saved at")).toBeVisible();

  await page.getByRole("button", { name: "Back", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Dashboard Villa", exact: true })).toBeVisible();
  const after = await tileNumber(page, "pricing");
  expect(after).toBeGreaterThan(before);
  await expect(page.getByTestId("tile-pricing-status")).not.toHaveText("Missing");
  const scoreAfter = Number((await page.getByRole("img", { name: /^Score / }).getAttribute("aria-label"))!.match(/(\d+)%/)![1]);
  expect(scoreAfter).toBeGreaterThanOrEqual(scoreBefore);
});

test("the progress view has no picture switch, and the score is inside the ring", async ({ page, request }) => {
  const workspace = await importSample(request);
  await page.goto(`/#/listing/${villa(workspace)}`);
  await expect(page.getByRole("button", { name: "Progress only" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Picture" })).toHaveCount(0);
  await expect(page.getByTestId("ring-score")).toBeVisible();
});

test("a tile can be hidden and shown again, and the choice is kept after a reload", async ({ page, request }) => {
  const workspace = await importSample(request);
  await page.goto(`/#/listing/${villa(workspace)}`);
  await expect(page.getByTestId("card-photos")).toBeVisible();
  await page.getByRole("button", { name: "Customise layout" }).click();
  await page.getByRole("checkbox", { name: "Photos" }).uncheck();
  await expect(page.getByTestId("card-photos")).toHaveCount(0);
  await page.reload();
  await expect(page.getByTestId("card-photos")).toHaveCount(0);
  await page.getByRole("button", { name: "Customise layout" }).click();
  await page.getByRole("checkbox", { name: "Photos" }).check();
  await expect(page.getByTestId("card-photos")).toBeVisible();
});

test("the score ring is always shown and is not one of the hideable tiles", async ({ page, request }) => {
  const workspace = await importSample(request);
  await page.goto(`/#/listing/${villa(workspace)}`);
  await page.getByRole("button", { name: "Customise layout" }).click();
  await expect(page.getByRole("checkbox", { name: "Overall progress" })).toHaveCount(0);
  await expect(page.getByTestId("ring-score")).toBeVisible();
});

test("a tile dragged to another place stays there after a reload", async ({ page, request }) => {
  const workspace = await importSample(request);
  await page.goto(`/#/listing/${villa(workspace)}`);
  const order = () => page.locator('[data-testid^="card-"]').evaluateAll((els) => els.map((e) => e.getAttribute("data-testid")));
  const before = await order();
  // Drag in small steps, as a person would; a single jump is too fast for the sorting to notice.
  const from = (await page.getByRole("button", { name: "Move Calendar and rates" }).boundingBox())!;
  const to = (await page.getByTestId("card-basics").boundingBox())!;
  await page.mouse.move(from.x + from.width / 2, from.y + from.height / 2);
  await page.mouse.down();
  await page.mouse.move(from.x + from.width / 2 + 10, from.y + from.height / 2 + 10, { steps: 5 });
  await page.mouse.move(to.x + to.width / 2, to.y + to.height / 2, { steps: 25 });
  await page.waitForTimeout(200);
  await page.mouse.up();
  await expect.poll(order).not.toEqual(before);
  const moved = await order();
  await page.reload();
  await expect.poll(order).toEqual(moved);
});

test("the strip lists the other listings in the workspace and jumps to them", async ({ page, request }) => {
  const workspace = await importSample(request);
  await page.goto(`/#/listing/${villa(workspace)}`);
  const cottage = workspace.listings.find((l) => l.name === "Dashboard Cottage")!;
  const link = page.locator(`a[href="#/listing/${cottage.id}"]`);
  await expect(link).toContainText("Dashboard Cottage");
  await link.click();
  await expect(page.getByRole("heading", { name: "Dashboard Cottage", exact: true })).toBeVisible();
});

test("the workspace shows listing cards that search and filter", async ({ page, request }) => {
  const workspace = await importSample(request);
  await page.goto(`/#/workspace/${workspace.id}`);
  const grid = page.getByTestId("listing-grid");
  await expect(grid.getByTestId("listing-card")).toHaveCount(2);
  await expect(grid.getByTestId("listing-card").filter({ hasText: "Dashboard Villa" })).toContainText("Missing:");
  await page.getByLabel("Search listings").fill("cottage");
  await expect(grid.getByTestId("listing-card")).toHaveCount(1);
  await page.getByLabel("Search listings").fill("");
  await page.getByLabel("Status").selectOption("ready");
  await expect(page.getByText("No listings match")).toBeVisible();
});

test("Settings: approved photo sources can be added and removed", async ({ page }) => {
  await page.goto("/#/settings");
  await expect(page.getByRole("heading", { name: "Approved photo sources", exact: true })).toBeVisible();
  await page.getByLabel("Website domain").fill("https://www.Settings-Photos.example/gallery");
  await page.getByRole("button", { name: "Add source" }).click();
  const row = page.locator("li").filter({ hasText: "settings-photos.example" });
  await expect(row).toBeVisible();
  await row.getByRole("button", { name: "Remove" }).click();
  await expect(page.locator("li").filter({ hasText: "settings-photos.example" })).toHaveCount(0);
});

test("a photo from an approved source starts allowed; mark-all asks first and can be undone", async ({ page, request }) => {
  const workspace = await importSample(request);
  const id = villa(workspace);
  // Approve a source, then paste one photo from it and one from an unknown site.
  await request.post(`${API}/api/settings/photo-sources`, { data: { domain: "pics-approved.example" } });
  const added = (await (await request.post(`${API}/api/listings/${id}/photos`, {
    data: { urls: ["https://pics-approved.example/front.jpg", "https://unknown-pics.example/side.jpg"] },
  })).json()) as { photos: { url: string; permission: string | null }[] };
  expect(added.photos.find((p) => p.url.includes("pics-approved"))!.permission).toBe("allowed");
  expect(added.photos.find((p) => p.url.includes("unknown-pics"))!.permission).toBeNull();

  await page.goto(`/#/workspace/${workspace.id}`);
  await expect(page.getByTestId("photo-counts")).toContainText("1 not set");
  await page.getByRole("button", { name: "Mark all photos in this workspace as allowed" }).click();
  const dialog = page.getByRole("dialog", { name: "Confirm marking photos" });
  await expect(dialog).toContainText("marks the 1 photo that is not set");
  await dialog.getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByTestId("photo-counts")).toContainText("1 not set");

  await page.getByRole("button", { name: "Mark all photos in this workspace as allowed" }).click();
  await page.getByRole("button", { name: "Yes, mark them allowed" }).click();
  await expect(page.getByText("1 photo marked allowed")).toBeVisible();
  await expect(page.getByTestId("photo-counts")).toContainText("0 not set");
  await page.getByRole("button", { name: "Undo this" }).click();
  await expect(page.getByTestId("photo-counts")).toContainText("1 not set");
});

test("Identities: add a person on the workspace page and change their role", async ({ page, request }) => {
  const workspace = await importSample(request);
  await page.goto(`/#/workspace/${workspace.id}`);
  const card = page.locator("section").filter({ has: page.getByRole("heading", { name: "Identities", exact: true }) });
  await card.getByLabel("New person's name").fill("Ben Sample");
  await card.getByLabel("Email").last().fill("ben@example.com");
  await card.getByRole("button", { name: "Add person" }).click();
  // The name is typed into an input, so find the person by their role dropdown rather than by text.
  const role = card.getByLabel("Role of Ben Sample");
  await expect(role).toBeVisible();
  await role.selectOption("manager");
  await expect(card.getByLabel("Role of Ben Sample")).toHaveValue("manager");

  // The change is in the people history, and undoing it puts the old role back.
  // The history opens in a pop-up window from the Identities card.
  await card.getByText("Identity history", { exact: true }).locator("xpath=../..").getByRole("button", { name: "Open", exact: true }).click();
  const popup = page.getByTestId("identity-history-popup");
  await expect(popup.getByText("person edited: Ben Sample (role Member → Manager)")).toBeVisible();
  await popup.getByRole("button", { name: "Undo last change to people" }).click();
  await expect(card.getByLabel("Role of Ben Sample")).toHaveValue("member");
  await expect(popup.getByText("person edited: Ben Sample (role Member → Manager) (undone)")).toBeVisible();
});

// At 1440 by 900 the whole dashboard fits on one screen: nothing needs to be scrolled to.
test("the dashboard fits one 1440 by 900 screen without scrolling", async ({ page, request }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const workspace = await importSample(request);
  await page.goto(`/#/listing/${villa(workspace)}`);
  await expect(page.getByTestId("tile-pricing")).toBeVisible();
  const scrollable = await page.evaluate(() => document.documentElement.scrollHeight - window.innerHeight);
  expect(scrollable).toBeLessThanOrEqual(0);
});

// No tile cuts its text off, and no two pieces of text in a tile sit on top of each other.
test("tile text is not cut off and does not overlap at 1440 px", async ({ page, request }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const workspace = await importSample(request);
  await page.goto(`/#/listing/${villa(workspace)}`);
  await expect(page.getByTestId("tile-pricing")).toBeVisible();
  const problems = await page.evaluate(() => {
    const out: string[] = [];
    document.querySelectorAll<HTMLAnchorElement>('a[data-testid^="tile-"]').forEach((tile) => {
      if (tile.scrollWidth > tile.clientWidth + 1 || tile.scrollHeight > tile.clientHeight + 1) {
        out.push(`${tile.dataset.testid} is cut off`);
      }
      const parts = Array.from(tile.children).filter((c) => c.textContent && c.textContent.trim() !== "") as HTMLElement[];
      for (let i = 0; i < parts.length; i++) {
        for (let j = i + 1; j < parts.length; j++) {
          const a = parts[i].getBoundingClientRect();
          const b = parts[j].getBoundingClientRect();
          const overlap = a.left < b.right - 1 && b.left < a.right - 1 && a.top < b.bottom - 1 && b.top < a.bottom - 1;
          if (overlap) out.push(`${tile.dataset.testid}: "${parts[i].textContent}" overlaps "${parts[j].textContent}"`);
        }
      }
    });
    return out;
  });
  expect(problems).toEqual([]);
});

// Every section page has one breadcrumb trail and one Back button that returns to where the user came from.
test("a section page has one breadcrumb trail and a Back button that returns to the previous screen", async ({ page, request }) => {
  const workspace = await importSample(request);
  await page.goto(`/#/listing/${villa(workspace)}`);
  await expect(page.getByTestId("tile-pricing")).toBeVisible();
  await page.getByTestId("tile-pricing").click();
  const trail = page.getByRole("navigation", { name: "Breadcrumb" });
  await expect(trail).toContainText("Dashboard sample");
  await expect(trail).toContainText("Dashboard Villa");
  await expect(page.getByRole("link", { name: "Back to dashboard" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Back", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Back", exact: true }).click();
  await expect(page.getByTestId("tile-pricing")).toBeVisible();
});

// Long content opens in a pop-up window with its own scroll. It closes with Close, Escape, or a click outside it.
test("the missing list opens in a pop-up window and closes with Close, Escape, or a click outside", async ({ page, request }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const workspace = await importSample(request);
  await page.goto(`/#/listing/${villa(workspace)}`);
  const popup = page.getByTestId("missing-popup");
  const open = async () => {
    await page.getByText("What is still missing, and how the score works", { exact: true }).locator("xpath=../..").getByRole("button", { name: "Open", exact: true }).click();
    await expect(popup).toBeVisible();
  };
  await open();
  await page.keyboard.press("Escape");
  await expect(popup).toBeHidden();
  await open();
  await popup.getByRole("button", { name: "Close", exact: true }).click();
  await expect(popup).toBeHidden();
  await open();
  await page.mouse.click(5, 5);
  await expect(popup).toBeHidden();
  // The page itself did not grow to hold the list.
  const scrollable = await page.evaluate(() => document.documentElement.scrollHeight - window.innerHeight);
  expect(scrollable).toBeLessThanOrEqual(0);
});

// The Resources and links section lists every link from the listing. Broken ones are checked in the backend tests.
test("Resources and links lists the listing's links", async ({ page, request }) => {
  const workspace = await importSample(request);
  await page.goto(`/#/listing/${villa(workspace)}/links`);
  const table = page.getByTestId("links-table");
  await expect(table).toBeVisible();
  await expect(page.getByTestId("link-row").first()).toBeVisible();
  const kinds = await page.getByTestId("link-row").evaluateAll((rows) => rows.map((r) => r.querySelector("td")?.textContent ?? ""));
  expect(kinds.length).toBeGreaterThan(0);
});

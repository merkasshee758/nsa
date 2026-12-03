import path from "node:path";
import { expect, test, type APIRequestContext, type Locator, type Page } from "@playwright/test";
import { openCard, openSection } from "./helpers";

// The drop box on a listing: drop a PDF and a JPEG, paste text, see the counts, choose, answer the photo question, undo.
// Each test imports the sample for itself, into the page tests' own back end (see playwright.config.ts).
const API = "http://127.0.0.1:8011";
const FIXTURE = "../tests/fixtures/usvi-shape-sample.json";
const COTTAGE_WORKSPACE = "Shape sample cottage";
const DROP_DIR = path.resolve(process.cwd(), "../tests/fixtures/drop");

async function importCottage(request: APIRequestContext): Promise<{ workspaceId: number; listingId: number }> {
  const started = await request.post(`${API}/api/imports`, { data: { path: FIXTURE } });
  expect(started.ok()).toBeTruthy();
  const { import_id } = (await started.json()) as { import_id: number };
  let state = "running";
  for (let attempt = 0; attempt < 240 && (state === "running" || state === "queued"); attempt++) {
    state = ((await (await request.get(`${API}/api/imports/${import_id}`)).json()) as { state: string }).state;
    if (state === "running" || state === "queued") await new Promise((done) => setTimeout(done, 250));
  }
  expect(state).toBe("done");
  const workspaces = (await (await request.get(`${API}/api/imports/${import_id}/workspaces`)).json()) as {
    id: number; name: string; listings: { id: number; name: string }[];
  }[];
  const workspace = workspaces.find((w) => w.name === COTTAGE_WORKSPACE);
  const listing = workspace?.listings.find((l) => l.name === "Cottage");
  expect(workspace && listing, "the sample's cottage").toBeTruthy();
  return { workspaceId: workspace!.id, listingId: listing!.id };
}

async function openCottageDrop(page: Page, request: APIRequestContext): Promise<number> {
  const { workspaceId, listingId } = await importCottage(request);
  await page.goto(`/#/workspace/${workspaceId}`);
  await openCard(page, "Cottage");
  await expect(page.getByTestId("drop-box")).toBeVisible();
  return listingId;
}

function dropBox(page: Page): Locator {
  return page.getByTestId("drop-box");
}

async function dropFiles(page: Page, names: string[]): Promise<void> {
  await dropBox(page).locator('input[type="file"]').setInputFiles(names.map((n) => path.join(DROP_DIR, n)));
  await expect(page.getByTestId("drop-summary")).toBeVisible();
}

async function pasteText(page: Page, text: string): Promise<void> {
  await dropBox(page).getByPlaceholder("Paste text from a message, email, or page").fill(text);
  await dropBox(page).getByRole("button", { name: "Read pasted text", exact: true }).click();
  await expect(page.getByTestId("drop-summary")).toBeVisible();
}

// Shows one part of the summary. The counts are buttons that open the list behind them.
async function openCount(page: Page, part: "filled" | "updated" | "choices" | "not_understood"): Promise<void> {
  const count = page.getByTestId(`drop-count-${part}`);
  if ((await count.getAttribute("aria-expanded")) !== "true") await count.click();
}

async function countText(page: Page, part: "filled" | "updated" | "choices" | "not_understood"): Promise<number> {
  const text = (await page.getByTestId(`drop-count-${part}`).textContent()) ?? "";
  return Number(text.split(":").pop()?.trim());
}

test("drop a printed PDF and a JPEG: the summary counts add up and the files are kept", async ({ page, request }) => {
  await openCottageDrop(page, request);
  await dropFiles(page, ["printed.pdf", "tilted.jpg"]);

  const summary = page.getByTestId("drop-summary");
  await expect(summary.getByText("Files kept: printed.pdf, tilted.jpg")).toBeVisible();
  const filled = await countText(page, "filled");
  const updated = await countText(page, "updated");
  const choices = await countText(page, "choices");
  expect(filled).toBeGreaterThan(0);
  expect(filled + updated + choices).toBeGreaterThan(filled);

  // Each count opens its own list, and the filled list says where each value came from.
  await openCount(page, "filled");
  const filledList = page.getByTestId("drop-list-filled");
  await expect(filledList.locator("li")).toHaveCount(filled);
  await expect(filledList).toContainText("printed.pdf, pdf");
  await expect(filledList).toContainText("Price: $550.00");
  await expect(filledList).toContainText("Space: Bedroom 1 (printed.pdf, pdf)");
});

test("paste text, and a title that differs from the listing is a choice: Keep mine and Use this", async ({ page, request }) => {
  const listingId = await openCottageDrop(page, request);
  // Type a name by hand first. A drop must not replace it.
  const typed = await request.patch(`${API}/api/listings/${listingId}`, { data: { name: "Our own name" } });
  expect(typed.ok()).toBeTruthy();
  await page.reload();

  await pasteText(page, "Belle Vue Villa\nGuests: 8  Bedrooms: 3  Beds: 4  Bathrooms: 3\nCheck-in: 3:00 PM  Check-out: 11:00 AM");
  await expect(page.getByTestId("drop-summary").getByText("Files kept: pasted text")).toBeVisible();

  await openCount(page, "choices");
  const choices = page.getByTestId("drop-list-choices");
  const nameChoice = choices.locator("div.rounded-xl").filter({ hasText: "Title" });
  await expect(nameChoice.getByRole("button", { name: "Keep mine (Our own name)" })).toBeVisible();
  await expect(nameChoice.getByRole("button", { name: "Use this (Belle Vue Villa)" })).toBeVisible();

  // Keep mine: the listing keeps its name and the choice goes away.
  await nameChoice.getByRole("button", { name: "Keep mine (Our own name)" }).click();
  await expect(nameChoice).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Our own name", exact: true })).toBeVisible();
});

test("Use this on a choice applies the dropped value", async ({ page, request }) => {
  const listingId = await openCottageDrop(page, request);
  await request.patch(`${API}/api/listings/${listingId}`, { data: { name: "Our own name" } });
  await page.reload();
  await pasteText(page, "Belle Vue Villa\nGuests: 8  Bedrooms: 3");

  await openCount(page, "choices");
  const nameChoice = page.getByTestId("drop-list-choices").locator("div.rounded-xl").filter({ hasText: "Title" });
  await nameChoice.getByRole("button", { name: "Use this (Belle Vue Villa)" }).click();
  await expect(nameChoice).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Belle Vue Villa", exact: true })).toBeVisible();
});

test("a property photo asks one question; Yes adds it, and undoing the drop takes it back", async ({ page, request }) => {
  await openCottageDrop(page, request);
  await dropFiles(page, ["property-photo.jpg"]);

  const question = page.getByTestId("drop-photo-question");
  await expect(question).toContainText("property-photo.jpg");
  await expect(question).toContainText("Add it to the listing's photos?");
  await question.getByRole("button", { name: "Yes, add it to the photos", exact: true }).click();
  await expect(question.getByText("Added to the photos.", { exact: true })).toBeVisible();
  await expect(question.getByRole("button", { name: "Yes, add it to the photos", exact: true })).toHaveCount(0);

  // The photos section shows the picture, even though it has no web address yet.
  await openSection(page, "photos");
  await expect(page.getByText("property-photo.jpg", { exact: true })).toBeVisible();
  await page.goto(page.url().replace(/\/photos\/?$/, ""));
  await expect(page.getByTestId("tile-basics")).toBeVisible();

  await page.getByRole("button", { name: "Undo this drop", exact: true }).click();
  await expect(page.getByTestId("drop-summary")).toHaveCount(0);
});

test("a photo question answered No adds nothing", async ({ page, request }) => {
  await openCottageDrop(page, request);
  await dropFiles(page, ["property-photo.jpg"]);
  const question = page.getByTestId("drop-photo-question");
  await question.getByRole("button", { name: "No, not a photo", exact: true }).click();
  await expect(question.getByText("Not added to the photos.", { exact: true })).toBeVisible();
});

test("Undo this drop removes what the drop filled", async ({ page, request }) => {
  await openCottageDrop(page, request);
  await dropFiles(page, ["printed.pdf"]);
  await expect(page.getByTestId("drop-count-filled")).toBeVisible();
  await page.getByRole("button", { name: "Undo this drop", exact: true }).click();
  await expect(page.getByTestId("drop-summary")).toHaveCount(0);
  await expect(page.getByText("Saved at")).toBeVisible();
});

test("a broken file shows a plain message, and nothing is kept", async ({ page, request }) => {
  await openCottageDrop(page, request);
  await dropBox(page).locator('input[type="file"]').setInputFiles({
    name: "broken.pdf", mimeType: "application/pdf", buffer: Buffer.from("this is not a pdf"),
  });
  await expect(page.getByRole("alert")).toContainText("could not read 'broken.pdf'");
  await expect(page.getByTestId("drop-summary")).toHaveCount(0);
});

test("a line nobody can place is counted under Not understood and listed with its file", async ({ page, request }) => {
  await openCottageDrop(page, request);
  await pasteText(page, "Belle Vue Villa\nA line about the view that nothing here can place");
  await expect(page.getByTestId("drop-count-not_understood")).toHaveText("Not understood: 1");
  await openCount(page, "not_understood");
  await expect(page.getByTestId("drop-list-not-understood")).toContainText("A line about the view");
  await expect(page.getByTestId("drop-list-not-understood")).toContainText("pasted text");
});

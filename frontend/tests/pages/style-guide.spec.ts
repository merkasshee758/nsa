import { expect, test } from "@playwright/test";

// The Style guide shows every component and its states, from the same components the pages use.
test("the style guide shows every component and its states", async ({ page }) => {
  await page.goto("/#/style-guide");
  await expect(page.getByRole("heading", { name: "Style guide", exact: true })).toBeVisible();
  for (const title of ["Colour", "Type", "Buttons", "Tags", "Score ring and progress", "Stat cards", "Fields", "Table", "Records", "Calendar day", "Side panel", "Empty and loading"]) {
    await expect(page.getByRole("heading", { name: title, exact: true })).toBeVisible();
  }
  await expect(page.getByRole("button", { name: "Save changes" }).first()).toBeVisible();
  await expect(page.getByRole("progressbar", { name: "Done", exact: true })).toHaveAttribute("aria-valuenow", "100");
  await expect(page.getByRole("status", { name: "Loading the calendar" })).toBeVisible();
});

// A busy button keeps its label and says it is busy, and is not removed from the keyboard order.
test("a busy button keeps its label and is not disabled", async ({ page }) => {
  await page.goto("/#/style-guide");
  const busy = page.getByRole("button", { name: "Saving…" });
  await expect(busy).toHaveAttribute("aria-disabled", "true");
  await expect(busy).toHaveJSProperty("disabled", false);
});

// The sidebar has the style guide and marks it as the current page.
test("the style guide is in the navigation and marked as current", async ({ page }) => {
  await page.goto("/#/style-guide");
  await expect(page.getByRole("link", { name: "Style guide" })).toHaveAttribute("aria-current", "page");
});

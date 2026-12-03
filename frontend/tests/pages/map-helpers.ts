import type { BrowserContext } from "@playwright/test";

// The tests never reach Mapbox. Every Mapbox address gets a stand-in: the style is a blank page, and anything
// else (such as usage reports) gets an empty reply. The real token is never used by the tests.
const BLANK_STYLE = JSON.stringify({
  version: 8,
  sources: {},
  layers: [{ id: "blank", type: "background", paint: { "background-color": "#dfe6f2" } }],
});

export async function stopMapbox(context: BrowserContext): Promise<void> {
  // The browser checks cross-origin replies, so each stand-in says the page may read it.
  const cors = { "Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "*", "Access-Control-Allow-Methods": "*" };
  await context.route(/mapbox\.com/, (route) => {
    if (route.request().method() === "OPTIONS") return route.fulfill({ status: 204, headers: cors, body: "" });
    if (route.request().url().includes("/styles/")) {
      return route.fulfill({ status: 200, contentType: "application/json", headers: cors, body: BLANK_STYLE });
    }
    return route.fulfill({ status: 204, headers: cors, body: "" });
  });
}

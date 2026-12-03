import { expect, test } from "@playwright/test";
import { distanceKm, FAR_KM, parseLatLng } from "../../src/ui/coords";
import { tokenState } from "../../src/mapToken";

// A public Mapbox token is the only kind the browser may use. Nothing is printed here.
test("the map token check accepts a public token and refuses a missing or secret one", () => {
  expect(tokenState("")).toBe("missing");
  expect(tokenState("pk.test-fake-token")).toBe("ok");
  expect(tokenState("sk.test-secret-looking-value")).toBe("not_public");
});

test("the coordinate box reads a pair in either separator and names each problem", () => {
  expect(parseLatLng("18.33, -64.79")).toEqual({ spot: { latitude: 18.33, longitude: -64.79 } });
  expect(parseLatLng("  18.33   -64.79 ")).toEqual({ spot: { latitude: 18.33, longitude: -64.79 } });
  expect(parseLatLng("")).toEqual({ spot: null });
  expect(parseLatLng("18.33")).toHaveProperty("error");
  expect(parseLatLng("north, 5")).toHaveProperty("error");
  expect(parseLatLng("-91, 5")).toEqual({ error: "Latitude must be between -90 and 90." });
  expect(parseLatLng("5, 181")).toEqual({ error: "Longitude must be between -180 and 180." });
});

test("the distance check measures in kilometres, and the warning starts at 50", () => {
  const villa = { latitude: 18.352, longitude: -64.761 };
  expect(distanceKm(villa, villa)).toBeCloseTo(0, 6);
  expect(distanceKm(villa, { latitude: 18.9, longitude: -64.0 })).toBeGreaterThan(FAR_KM);
  expect(distanceKm(villa, { latitude: 18.36, longitude: -64.76 })).toBeLessThan(FAR_KM);
});

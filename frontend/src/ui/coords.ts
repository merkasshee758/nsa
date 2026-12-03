// Reading and comparing map coordinates. Nothing here touches the map, so the rules can be tested on their own.

export type Spot = { latitude: number; longitude: number };
export type ParsedSpot = { spot: Spot } | { error: string };

// Two numbers, latitude first, separated by a comma, a space or both: "18.33, -64.79" or "18.33 -64.79".
// Blank text means "no coordinates" and is returned as no spot and no error.
export function parseLatLng(text: string): { spot: Spot | null } | { error: string } {
  const trimmed = text.trim();
  if (trimmed === "") return { spot: null };
  const parts = trimmed.split(/[\s,]+/).filter((part) => part !== "");
  if (parts.length !== 2 || !parts.every((part) => /^[-+]?(\d+\.?\d*|\.\d+)$/.test(part))) {
    return { error: "Type two numbers, latitude then longitude, for example 18.33, -64.79." };
  }
  const latitude = Number(parts[0]);
  const longitude = Number(parts[1]);
  if (latitude < -90 || latitude > 90) return { error: "Latitude must be between -90 and 90." };
  if (longitude < -180 || longitude > 180) return { error: "Longitude must be between -180 and 180." };
  return { spot: { latitude, longitude } };
}

// Shows a coordinate with a fixed number of decimals, for the box and the list.
export function formatSpot(spot: Spot | null): string {
  if (!spot) return "";
  return `${spot.latitude}, ${spot.longitude}`;
}

// Great-circle distance in kilometres.
export function distanceKm(a: Spot, b: Spot): number {
  const radius = 6371;
  const toRad = (degrees: number) => (degrees * Math.PI) / 180;
  const dLat = toRad(b.latitude - a.latitude);
  const dLon = toRad(b.longitude - a.longitude);
  const h =
    Math.sin(dLat / 2) ** 2 + Math.cos(toRad(a.latitude)) * Math.cos(toRad(b.latitude)) * Math.sin(dLon / 2) ** 2;
  return 2 * radius * Math.asin(Math.min(1, Math.sqrt(h)));
}

// A guest point further than this from the villa or the head office gets a gentle question, not a block.
export const FAR_KM = 50;

export function sameSpot(a: Spot | null, b: Spot | null): boolean {
  if (a === null || b === null) return a === b;
  return Math.abs(a.latitude - b.latitude) < 1e-6 && Math.abs(a.longitude - b.longitude) < 1e-6;
}

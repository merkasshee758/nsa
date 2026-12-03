export type TokenState = "ok" | "missing" | "not_public";

// A public Mapbox token starts with "pk.". A secret token must never be used in the browser, so it is refused.
export function tokenState(token: string): TokenState {
  if (token === "") return "missing";
  return token.startsWith("pk.") ? "ok" : "not_public";
}

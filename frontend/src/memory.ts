// Remembers the listing that was open last, so the app can reopen it.

const KEY = "nsa.lastListing";

export interface LastListing {
  id: number;
  name: string;
}

export function lastListing(): LastListing | null {
  try {
    const raw = window.localStorage.getItem(KEY);
    return raw ? (JSON.parse(raw) as LastListing) : null;
  } catch {
    return null;
  }
}

export function rememberListing(listing: LastListing): void {
  window.localStorage.setItem(KEY, JSON.stringify(listing));
}

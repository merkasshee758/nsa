import { CheckItem } from "../types";

// The dashboard sections. Each score item belongs to exactly one section, so a tile's progress
// is worked out from the same items as the score.
export interface SectionDef {
  id: string;
  title: string;
  keys: string[];
}

export const SECTIONS: SectionDef[] = [
  {
    id: "basics",
    title: "Basics",
    keys: ["name", "type", "description", "group_size", "duration", "cuisine", "make", "model", "year",
      "seats", "transmission", "fuel", "min_driver_age", "service_area", "event_dates", "type_details", "reviews"],
  },
  { id: "photos", title: "Photos", keys: ["photo", "room_photos"] },
  {
    id: "pricing",
    title: "Calendar and rates",
    keys: ["price_rule", "price_night", "price_person_group", "price_block", "price_seat_trip",
      "price_hour_day_week", "price_hour", "price_person", "price_ticket", "capacity", "check_times", "seasons"],
  },
  {
    id: "rooms",
    title: "Spaces and amenities",
    keys: ["bedrooms", "bathrooms", "boat_or_venue", "vehicle_or_vessel", "staff_or_service", "venue_or_place",
      "rooms_amenities", "accessibility"],
  },
  { id: "locations", title: "Locations", keys: ["coordinates", "meeting_point", "pickup_point", "pickup_dropoff", "resource_location"] },
  { id: "policies", title: "Policies", keys: ["cancellation", "access", "departure_times", "pickup_return_hours", "opening_hours"] },
  { id: "people", title: "Identities", keys: ["owner_contact", "owner"] },
  // Not scored: it lists the links from this listing, and flags the broken ones.
  { id: "links", title: "Resources and links", keys: [] },
];

export type TileStatus = "done" | "partly" | "missing" | "fix" | "not_needed";

export interface TileState {
  status: TileStatus;
  passed: number;
  total: number;
  fixes: string[];
}

export const STATUS_TEXT: Record<TileStatus, string> = {
  done: "Done",
  partly: "Partly",
  missing: "Missing",
  fix: "Fix",
  not_needed: "Not needed",
};

export function tileState(
  section: SectionDef,
  checks: CheckItem[],
  fixes: { section: string; text: string }[],
  links: { broken: boolean }[] = [],
): TileState {
  if (section.id === "links") {
    const broken = fixes.filter((f) => f.section === "links").map((f) => f.text);
    const working = links.filter((l) => !l.broken).length;
    let status: TileStatus;
    if (broken.length > 0) status = "fix";
    else if (links.length === 0) status = "missing";
    else status = "done";
    return { status, passed: working, total: links.length, fixes: broken };
  }
  const items = checks.filter((c) => section.keys.includes(c.key));
  const passed = items.filter((c) => c.passed).length;
  const problems = fixes.filter((f) => f.section === section.id).map((f) => f.text);
  let status: TileStatus;
  if (problems.length > 0) status = "fix";
  else if (items.length === 0) status = "not_needed";
  else if (passed === items.length) status = "done";
  else if (passed === 0) status = "missing";
  else status = "partly";
  return { status, passed, total: items.length, fixes: problems };
}

// The first thing to do: the first missing required item, else the first nice-to-have.
export function nextToDo(requiredMissing: string[], missing: string[]): string | null {
  return requiredMissing[0] ?? missing[0] ?? null;
}

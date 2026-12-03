// Simple line icons for each kind of listing. Drawn in the same style as the Lucide icon set (MIT licence),
// written out here so no icon package has to be installed.

const PATHS: Record<string, string[]> = {
  // house with a chimney: stays, and villas
  house: ["M3 10.5 12 3l9 7.5", "M5 9.5V21h14V9.5", "M10 21v-6h4v6"],
  // building: hotels and resorts (used when a stay is a hotel)
  building: ["M4 21V5a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v16", "M16 9h3a1 1 0 0 1 1 1v11", "M3 21h18", "M8 8h2", "M8 12h2", "M8 16h2"],
  // car: vehicle rentals, taxis, shuttles and transfers
  car: ["M5 16V11l2-5h10l2 5v5", "M3 16h18", "M7 16v2", "M17 16v2", "M5 11h14"],
  // sailboat: vessels, water taxis and boat charters
  boat: ["M3 17h18l-3 4H6z", "M12 3v14", "M12 4l6 11h-6", "M11 7 5 14h6"],
  // compass: activities and tours
  compass: ["M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z", "M15.5 8.5 13 13l-4.5 2 2.5-4.5z"],
  // plate and cutlery: eats
  plate: ["M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z", "M12 7a5 5 0 1 0 0 10 5 5 0 0 0 0-10z"],
  // ticket: events
  ticket: ["M3 8V5h18v3a2 2 0 0 0 0 4v3H3v-3a2 2 0 0 0 0-4z", "M14 5v14"],
  // concierge bell: services
  bell: ["M4 17h16", "M6 17a6 6 0 0 1 12 0", "M12 5v2", "M3 20h18"],
  // taxi: other rides
  taxi: ["M4 13l2-6h12l2 6", "M3 13h18v5H3z", "M7 18v2", "M17 18v2", "M10 3h4"],
  // tag: anything not sorted yet
  tag: ["M3 12V4h8l10 10-8 8z", "M7.5 8a.5.5 0 1 0 0-1 .5.5 0 0 0 0 1"],
};

// Team type slugs (reference/team-vocabulary.json) that map to a car or a boat, inside the rides and stays categories.
const CAR_TYPES = new Set(["vehicle-rental", "taxi", "shuttle", "private-transfer"]);
const BOAT_TYPES = new Set(["vessel-rental", "water-taxi", "liveaboard", "charter"]);

export interface ListingLook {
  category?: string | null;   // stay, activities, events, eats, rides, flights, services
  listingType?: string | null; // a team type slug such as vehicle-rental
  dwelling?: string | null;    // for stays: villa, house, cabin ... (ours, not exported)
}

// The icon comes from the category first. Only rides and boats look at the type to pick a car or a boat.
export function iconFor(look: ListingLook): string {
  const category = look.category ?? "";
  const type = look.listingType ?? "";
  if (category === "stay") return BOAT_TYPES.has(type) ? "boat" : "house";
  if (category === "eats") return "plate";
  if (category === "activities") return BOAT_TYPES.has(type) ? "boat" : "compass";
  if (category === "events") return "ticket";
  if (category === "services") return "bell";
  if (category === "rides") {
    if (BOAT_TYPES.has(type)) return "boat";
    if (CAR_TYPES.has(type)) return "car";
    return "taxi";
  }
  return "tag";
}

// What the owner reads under the name: "Villa (stay)" for a villa, otherwise the type in plain words.
export function typeText(look: ListingLook & { label?: string | null }): string {
  if (look.category === "stay" && look.dwelling === "villa") return "Villa (stay)";
  return look.label ?? (look.listingType ? look.listingType.replace(/-/g, " ") : "No type yet");
}

export function TypeIcon(props: ListingLook & { className?: string }) {
  const name = iconFor(props);
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.75}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className={props.className ?? "h-10 w-10 text-ink-2"}
      data-icon={name}
    >
      {PATHS[name].map((d) => (
        <path key={d} d={d} />
      ))}
    </svg>
  );
}

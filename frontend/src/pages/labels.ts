// Plain words for the screens. The team's list uses short names (length_ft, subkind); owners see these.

// What each space can be. The first column is the team's name for it; the second is what the owner sees.
export const SPACE_TYPES: { subkind: string; label: string }[] = [
  { subkind: "bedroom", label: "Bedroom" },
  { subkind: "bathroom", label: "Bathroom" },
  { subkind: "kitchen", label: "Kitchen" },
  { subkind: "living_room", label: "Living room" },
  { subkind: "dining_room", label: "Dining room" },
  { subkind: "pool", label: "Pool" },
  { subkind: "deck", label: "Deck" },
  { subkind: "garden", label: "Garden" },
  { subkind: "garage", label: "Garage" },
];

// Names of details and attributes that owners see instead of the team's short names.
const WORDS: Record<string, string> = {
  seats: "Seats",
  heated: "Heated",
  jets: "Jets",
  btu: "Cooling power (BTU)",
  inverter: "Inverter",
  remote: "Remote control",
  streaming_apps: "Streaming apps",
  smart: "Smart TV",
  cable: "Cable",
  size_in: "Size (inches)",
  size: "Size",
  brand: "Brand",
  type: "Type",
  fuel: "Fuel",
  burners: "Burners",
  grade: "Grade",
  kind: "Kind",
  speed_mbps: "Speed (Mbps)",
  coverage: "Covers",
  drinkable: "Drinkable",
  length_ft: "Length (feet)",
  width_ft: "Width (feet)",
  depth_ft: "Depth (feet)",
  saltwater: "Saltwater",
  fenced: "Fenced",
  quantity: "How many",
};

// Turns a team name such as "length_ft" into words an owner reads.
export function plainLabel(name: string): string {
  if (WORDS[name]) return WORDS[name];
  const words = name.replace(/_/g, " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}

// How a price is charged, in plain words.
export const PER_OPTIONS: { value: string; label: string }[] = [
  { value: "per_night", label: "per night" },
  { value: "per_day", label: "per day" },
  { value: "per_hour", label: "per hour" },
  { value: "per_person", label: "per guest" },
  { value: "week", label: "per week" },
  { value: "flat", label: "one charge per booking" },
];

// A price line, for example "$8,960 per week (7 nights)" or "$400 per night".
export function priceLine(amount: string | null, frequency: string | null, weekly: boolean): string {
  if (amount == null || amount === "") return "No price yet";
  const dollars = Number(amount).toLocaleString("en-US", { style: "currency", currency: "USD", minimumFractionDigits: 0, maximumFractionDigits: 2 });
  if (weekly) return `${dollars} per week (7 nights)`;
  const per = PER_OPTIONS.find((option) => option.value === frequency);
  return per && per.value !== "week" && per.value !== "flat" ? `${dollars} ${per.label}` : `${dollars} one charge per booking`;
}

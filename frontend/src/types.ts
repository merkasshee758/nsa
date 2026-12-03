// The shapes the API sends back. Keep in step with backend/app/editor.py.

export interface WorkspaceRow {
  id: number;
  name: string;
  country: string;
  ready: number;
  total: number;
  average: number;
  price_check: number;
}

// One open price flag: a price on a listing that may be wrong.
export interface PriceItem {
  flag: "weekly_per_unit" | "possible_duplicate" | "may_belong_elsewhere";
  title: string;
  importer_unsafe: boolean;
  why: string;
  workspace_id: number;
  workspace_name: string;
  listing_id: number;
  listing_name: string;
  link_id: number;
  rule_id: number;
  rule_name: string;
  amount: string;
  frequency: string | null;
  currency: string | null;
  season: string;
  keeper_name?: string;
  keeper_named?: boolean;
  keeper_amount?: string;
  keeper_frequency?: string | null;
  keeper_season?: string;
  other_listing_name?: string;
}

export interface PriceSection {
  id: number;
  name: string;
  items: PriceItem[];
}

export interface PriceCheckPage {
  total: number;
  sections: PriceSection[];
}

export interface WorkspacePage {
  total: number;
  offset: number;
  limit: number;
  items: WorkspaceRow[];
  totals: { businesses: number; listings: number; ready: number; to_check: number };
}

export interface WorkspaceListing {
  id: number;
  name: string;
  listing_type: string | null;
  category: string | null;
  dwelling: string | null;
  status: string;
  score: number | null;
  top_missing: string[];
  cover_url: string | null;
}

export interface Person {
  id: number;
  name: string;
  email: string;
  phone: string;
  role: string;
  role_name: string;
}

export interface HistoryLine {
  id: number;
  changed_utc: string;
  summary: string;
  undone: boolean;
}

export interface WorkspaceDetail {
  id: number;
  name: string;
  country: string;
  ready: number;
  total: number;
  average: number;
  people: Person[];
  people_history: HistoryLine[];
  photos: { not_set: number; allowed: number; not_allowed: number };
}

// One page of a workspace's listings, filtered and sorted by the server.
export interface WorkspaceListingsPage {
  total: number;
  offset: number;
  limit: number;
  items: WorkspaceListing[];
  types: string[];
}

export interface Amenity {
  id: number;
  key: string;
  quantity: number | null;
  details: Record<string, unknown> | null;
}

export interface Room {
  id: number;
  name: string;
  kind: string | null;
  subkind: string | null;
  // The type the owner chose on screen (for example living_room). The team subkind is saved separately.
  screen_type: string;
  amenities: Amenity[];
  rooms: Room[];
  // Only the amenities that fit this place (their goes-on list has it).
  catalog: { key: string; name: string; counted: boolean; details: Record<string, string | string[]> }[];
  attributes: Record<string, unknown>;
  // How many guests a building holds (buildings only).
  capacity: number | null;
  // For a space: the attributes the team's list allows (for example a pool's length), with their types.
  attribute_spec: Record<string, string | string[]>;
}

// What "Create rooms from the description" would make, before anything is saved.
export interface RoomsPlan {
  building: string;
  counts: Record<string, number>;
  names: string[];
}

export interface RuleLink {
  id: number;
  link_id: number;
  name: string;
  type: string;
  subtype: string | null;
  description: string | null;
  value: string | null;
  weekly?: boolean;
  amount: string | null;
  frequency: string | null;
  currency: string | null;
  season: string | null;
  season_start: string | null;
  season_end: string | null;
  min_days: number | null;
  max_days: number | null;
  check_in_time: string | null;
  check_out_time: string | null;
  blocked_start: string | null;
  blocked_end: string | null;
  // "rate" for a normal price, "fee" for an extra charge.
  kind: "rate" | "fee";
  // How many listings in the business use this price.
  shared_by: number;
}

export interface OtherRule {
  id: number;
  name: string;
  type: string;
  subtype: string | null;
}

export interface HistoryEntry {
  id: number;
  changed_utc: string;
  summary: string;
  undone: boolean;
}

// One item on the score list: whether it passes and how many points it is worth.
export interface CheckItem {
  key: string;
  name: string;
  required: boolean;
  passed: boolean;
  points: number;
  missing: string;
  group: string;
}

export interface Place {
  id: number;
  role: string | null;
  address: string | null;
  city?: string | null;
  country_code?: string | null;
  latitude: number | null;
  imported_latitude?: number | null;
  imported_longitude?: number | null;
  longitude: number | null;
}

export interface ListingDetail {
  id: number;
  workspace_id: number;
  workspace_name: string;
  name: string;
  category: string | null;
  dwelling: string | null;
  description: string | null;
  listing_type: string | null;
  type_guessed: boolean;
  types: string[];
  is_bookable: boolean | null;
  is_bookable_guessed: boolean;
  score: number | null;
  checks: CheckItem[];
  status: string;
  required_missing: string[];
  missing: string[];
  locations: {
    head_office: Place | null;
    resources: { id: number; name: string; kind: string | null; subkind: string | null; location: Place | null }[];
    points: Place[];
    roles: { value: string; name: string }[];
  };
  owner: { id: number; email: string | null; phone: string | null } | null;
  people: Person[];
  people_history: HistoryLine[];
  fixes: { section: string; text: string }[];
  // Every link from this listing: rates and policies, photos, spaces and resources.
  links: { kind: string; name: string; broken: boolean; reason: string | null }[];
  rules: RuleLink[];
  other_rules: OtherRule[];
  frequencies: string[];
  resources: Room[];
  amenity_catalog: { key: string; name: string; counted: boolean; details: Record<string, string | string[]> }[];
  policy_kinds: string[];
  space_subkinds: string[];
  photos: { id: number; link_id: number; name: string; url: string; permission: "allowed" | "not_allowed" | null; cover: boolean }[];
  cover_url?: string | null;
  history: HistoryEntry[];
}

import { useEffect, useRef, useState } from "react";
import { buttonClass, INPUT_CLASS, Select } from "../ui";
import { PinMap, PIN_COLOUR, ROLE_NAMES, type MapPin, type PinRole } from "../ui/PinMap";
import { distanceKm, FAR_KM, formatSpot, parseLatLng, sameSpot, type Spot } from "../ui/coords";
import { useLeaveGuard } from "../ui/useLeaveGuard";
import type { ListingDetail } from "../types";

type Locations = ListingDetail["locations"];
type Place = Locations["points"][number];
type Send = (method: string, url: string, body?: unknown, what?: string) => Promise<boolean>;

const GUEST_ROLES: PinRole[] = ["meeting_point", "pickup", "dropoff"];
const ROLE_OPTIONS = Object.keys(ROLE_NAMES) as PinRole[];

// One pin as it was saved: the business's headquarters, one "Where it is" per villa, car or boat, guest points,
// and any new pin not yet saved (kind "new").
type Base = {
  key: string;
  kind: "head" | "where" | "point" | "new";
  id: number | null; // the guest point's id, or the location row's id
  resourceId: number | null; // for "where": which villa, car or boat
  role: PinRole;
  address: string;
  spot: Spot | null;
  original: Spot | null;
};

// What the user has changed about one pin. Nothing here is saved until "Save location" is pressed.
type Draft = { role?: PinRole; resourceId?: number | null; address?: string; spot?: Spot | null; removed?: boolean };

type Effective = Base & { effRole: PinRole; effAddress: string; effSpot: Spot | null; effResource: number | null; removed: boolean };

const spotOf = (p: Place | null | undefined): Spot | null =>
  p && p.latitude != null && p.longitude != null ? { latitude: p.latitude, longitude: p.longitude } : null;
const originalOf = (p: Place | null | undefined): Spot | null =>
  p && p.imported_latitude != null && p.imported_longitude != null
    ? { latitude: p.imported_latitude, longitude: p.imported_longitude }
    : null;

function savedPins(locations: Locations): Base[] {
  const head = locations.head_office;
  const pins: Base[] = [
    { key: "head", kind: "head", id: head?.id ?? null, resourceId: null, role: "headquarters",
      address: head?.address ?? "", spot: spotOf(head), original: originalOf(head) },
  ];
  for (const res of locations.resources) {
    pins.push({ key: `res:${res.id}`, kind: "where", id: res.location?.id ?? null, resourceId: res.id, role: "where",
      address: res.location?.address ?? "", spot: spotOf(res.location), original: originalOf(res.location) });
  }
  for (const point of locations.points) {
    pins.push({ key: `point:${point.id}`, kind: "point", id: point.id, resourceId: null,
      role: (point.role ?? "meeting_point") as PinRole, address: point.address ?? "",
      spot: spotOf(point), original: originalOf(point) });
  }
  return pins;
}

function applyDraft(base: Base, draft: Draft | undefined): Effective {
  return {
    ...base,
    effRole: draft?.role ?? base.role,
    effAddress: draft?.address ?? base.address,
    effSpot: draft?.spot !== undefined ? draft.spot : base.spot,
    effResource: draft?.resourceId !== undefined ? draft.resourceId : base.resourceId,
    removed: draft?.removed === true,
  };
}

function pinLabel(pin: Effective, resources: Locations["resources"]): string {
  if (pin.effRole === "where" && pin.effResource != null) {
    const name = resources.find((r) => r.id === pin.effResource)?.name;
    if (name) return `Where it is: ${name}`;
  }
  return ROLE_NAMES[pin.effRole];
}

// Turns the drafts into the list the server saves in one go. Problems stop the save and are shown.
function buildChanges(pins: Effective[], resources: Locations["resources"]) {
  const removes: Record<string, unknown>[] = [];
  const writes: Record<string, unknown>[] = [];
  const problems: string[] = [];
  let headquarters = 0;
  const wherePerResource = new Map<number, number>();

  for (const pin of pins) {
    if (pin.removed) {
      if (pin.kind === "point" && pin.id != null) removes.push({ op: "remove_point", id: pin.id });
      continue;
    }
    if (pin.kind === "new" && !pin.effSpot) {
      problems.push(`Place the new ${ROLE_NAMES[pin.effRole].toLowerCase()} pin on the map, or remove it.`);
      continue;
    }
    const sameKind = pin.effRole === pin.role && pin.kind !== "new";
    const unchanged = sameKind && pin.effAddress === pin.address && sameSpot(pin.effSpot, pin.spot) &&
      (pin.kind !== "where" || pin.effResource === pin.resourceId);
    if (pin.effRole === "headquarters") {
      headquarters += 1;
      if (pin.kind === "point" && pin.id != null) removes.push({ op: "remove_point", id: pin.id });
      if (!unchanged || pin.kind !== "head") {
        writes.push({ op: "head_office", address: pin.effAddress, latitude: pin.effSpot?.latitude ?? null, longitude: pin.effSpot?.longitude ?? null });
      }
    } else if (pin.effRole === "where") {
      if (pin.effResource == null) {
        problems.push("Choose which villa, car or boat a 'Where it is' pin belongs to.");
        continue;
      }
      wherePerResource.set(pin.effResource, (wherePerResource.get(pin.effResource) ?? 0) + 1);
      if (pin.kind === "point" && pin.id != null) removes.push({ op: "remove_point", id: pin.id });
      if (!unchanged || pin.kind !== "where") {
        writes.push({ op: "resource", resource_id: pin.effResource, address: pin.effAddress,
          latitude: pin.effSpot?.latitude ?? null, longitude: pin.effSpot?.longitude ?? null });
      }
    } else {
      if (!unchanged) {
        writes.push({ op: "point", id: pin.kind === "point" ? pin.id : null, role: pin.effRole, address: pin.effAddress,
          latitude: pin.effSpot?.latitude ?? null, longitude: pin.effSpot?.longitude ?? null });
      }
    }
  }
  if (headquarters > 1) problems.push("Only one pin can be the headquarters.");
  for (const [resourceId, count] of wherePerResource) {
    if (count > 1) {
      const name = resources.find((r) => r.id === resourceId)?.name ?? "this villa, car or boat";
      problems.push(`Only one pin can be where ${name} is.`);
    }
  }
  return { changes: [...removes, ...writes], problems };
}

// The four kinds of place on one map, and their saved and unsaved values. One save for all of them.
export function LocationsCard(props: { locations: Locations; base: string; send: Send }) {
  const { locations, base, send } = props;
  const [drafts, setDrafts] = useState<Record<string, Draft>>({});
  const [added, setAdded] = useState<Base[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  // A coordinate box that holds text which is not a valid pair. Saving waits until every box is fixed.
  const [coordErrors, setCoordErrors] = useState<Record<string, string>>({});
  const counter = useRef(0);
  const coordBlocked = Object.values(coordErrors).some((message) => message !== "");

  const pins = [...savedPins(locations), ...added].map((pin) => applyDraft(pin, drafts[pin.key]));
  const { changes, problems } = buildChanges(pins, locations.resources);
  const dirty = changes.length > 0 || added.length > 0;
  useLeaveGuard(dirty);

  const setDraft = (key: string, change: Draft) =>
    setDrafts((current) => ({ ...current, [key]: { ...current[key], ...change } }));

  const addPin = () => {
    counter.current += 1;
    const key = `new:${counter.current}`;
    setAdded((current) => [...current, { key, kind: "new", id: null, resourceId: null, role: "meeting_point",
      address: "", spot: null, original: null }]);
    setSelected(key);
  };

  const discard = () => {
    setDrafts({});
    setAdded([]);
    setSelected(null);
  };

  const save = async () => {
    setSaving(true);
    const saved = await send("POST", `${base}/locations/save`, { changes }, "locations");
    setSaving(false);
    if (saved) discard();
  };

  const mapPins: MapPin[] = pins
    .filter((pin) => !pin.removed)
    .map((pin) => ({ key: pin.key, role: pin.effRole, label: pinLabel(pin, locations.resources), spot: pin.effSpot, original: pin.original }));

  // Distance question: each guest point against the villa, car or boat (or the headquarters if none is placed).
  const reference = pins.find((p) => !p.removed && p.effRole === "where" && p.effSpot) ??
    pins.find((p) => !p.removed && p.effRole === "headquarters" && p.effSpot);
  const far = reference?.effSpot
    ? pins
        .filter((p) => !p.removed && GUEST_ROLES.includes(p.effRole) && p.effSpot)
        .map((p) => ({ pin: p, km: distanceKm(p.effSpot!, reference.effSpot!) }))
        .filter((item) => item.km > FAR_KM)
    : [];
  const referenceName = reference && reference.effRole === "where" ? reference.effResource != null
    ? locations.resources.find((r) => r.id === reference.effResource)?.name ?? "the villa" : "the villa"
    : "the headquarters";

  const current = pins.find((pin) => pin.key === selected) ?? null;

  return (
    <div className="space-y-6">
      <section aria-label="Locations on the map">
        <div className="gap-6 xl:flex">
          <div className="min-w-0 flex-1">
          <PinMap
            label="Locations"
            pins={mapPins}
            selectedKey={selected}
            onSelect={setSelected}
            onMove={(key, spot) => setDraft(key, { spot })}
          />
          </div>
          <div className="mt-6 space-y-4 xl:mt-0 xl:w-80 xl:shrink-0">
            <div>
              <div className="mb-2 flex items-center justify-between gap-2">
                <p className="text-sm font-medium text-ink">Pins</p>
                <button type="button" className={buttonClass("secondary")} onClick={addPin}>Add a guest pin</button>
              </div>
              <ul className="space-y-1" aria-label="Pins">
                {pins.filter((p) => !p.removed).map((pin) => (
                  <li key={pin.key}>
                    <button
                      type="button"
                      aria-pressed={pin.key === selected}
                      onClick={() => setSelected(pin.key)}
                      className={`flex w-full items-center gap-2 rounded-sm px-2 py-2 text-left text-sm ${
                        pin.key === selected ? "bg-accent-soft text-ink" : "text-ink-2 hover:bg-glass"
                      }`}
                    >
                      <span aria-hidden="true" className={`h-3 w-3 shrink-0 rounded-full ${PIN_COLOUR[pin.effRole]}`} />
                      <span className="min-w-0 flex-1 truncate">{pinLabel(pin, locations.resources)}</span>
                      <span className="shrink-0 text-xs text-muted">
                        {pin.effSpot ? formatSpot(pin.effSpot) : "No pin yet"}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            </div>

            {current && !current.removed && (
              <PinPanel
                key={current.key}
                pin={current}
                pins={pins}
                resources={locations.resources}
                onChange={(change) => setDraft(current.key, change)}
                onCoordError={(message) => setCoordErrors((c) => ({ ...c, [current.key]: message }))}
                onRemove={() => (current.kind === "new" ? discardNew(current.key) : setDraft(current.key, { removed: true }))}
              />
            )}
            {current?.removed && (
              <p className="text-sm text-ink-2">
                {ROLE_NAMES[current.effRole]} is removed. It is removed from the listing when you press Save location.{" "}
                <button type="button" className="underline underline-offset-4" onClick={() => setDraft(current.key, { removed: false })}>
                  Undo removal
                </button>
              </p>
            )}
          </div>
        </div>

        {locations.resources.length === 0 && (
          <p className="mt-3 text-sm text-muted">This listing uses no villa, car or boat yet, so there is no "Where it is" pin.</p>
        )}
        {far.map(({ pin, km }) => (
          <p key={pin.key} role="status" className="mt-3 rounded-sm border border-line bg-glass-strong p-3 text-sm text-ink">
            The {ROLE_NAMES[pin.effRole].toLowerCase()} is {Math.round(km)} km from {referenceName}. Is that right?
          </p>
        ))}
        {problems.map((problem) => (
          <p key={problem} role="alert" className="mt-3 text-sm text-danger">{problem}</p>
        ))}
        {coordBlocked && <p className="mt-3 text-sm text-danger">Fix the coordinates in the pin's box, then save.</p>}

        <div className="mt-4 flex flex-wrap items-center gap-3">
          <p role="status" className={`text-sm ${dirty ? "font-medium text-ink" : "text-muted"}`}>
            {dirty ? "Unsaved changes" : "No unsaved changes"}
          </p>
          <button
            type="button"
            className={buttonClass("primary")}
            disabled={!dirty || problems.length > 0 || coordBlocked || saving || changes.length === 0}
            onClick={() => void save()}
          >
            {saving ? "Saving…" : "Save location"}
          </button>
          <button type="button" className={buttonClass("secondary")} disabled={!dirty || saving} onClick={discard}>
            Discard changes
          </button>
        </div>
      </section>
    </div>
  );

  function discardNew(key: string) {
    setAdded((current) => current.filter((pin) => pin.key !== key));
    setDrafts((current) => {
      const next = { ...current };
      delete next[key];
      return next;
    });
    setSelected(null);
  }
}

// The selected pin's details: its role, address, coordinates (typed or pasted), reset and remove.
function PinPanel(props: {
  pin: Effective;
  pins: Effective[];
  resources: Locations["resources"];
  onChange: (change: Draft) => void;
  onRemove: () => void;
  onCoordError: (message: string) => void;
}) {
  const { pin, pins, resources, onChange, onCoordError } = props;
  const fixed = pin.kind === "head" || pin.kind === "where";
  const lat = pin.effSpot?.latitude ?? null;
  const lng = pin.effSpot?.longitude ?? null;
  const [coordText, setCoordText] = useState(formatSpot(pin.effSpot));
  const [coordError, setCoordError] = useState("");

  // Show the saved or dragged spot in the box, unless the box already says the same thing.
  useEffect(() => {
    const parsed = parseLatLng(coordText);
    const typed = "spot" in parsed ? parsed.spot : undefined;
    if (typed === undefined || !sameSpot(typed, lat === null || lng === null ? null : { latitude: lat, longitude: lng })) {
      setCoordText(lat === null || lng === null ? "" : formatSpot({ latitude: lat, longitude: lng }));
      setCoordError("");
    }
    // Only the spot itself matters here; the text is what the user is typing.
  }, [lat, lng]);

  // Tell the card when this box is wrong, and clear that when the box is left (the pin is changing).
  useEffect(() => () => onCoordError(""), []);

  const typeCoords = (text: string) => {
    setCoordText(text);
    const parsed = parseLatLng(text);
    if ("error" in parsed) {
      setCoordError(parsed.error);
      onCoordError(parsed.error);
      return;
    }
    setCoordError("");
    onCoordError("");
    onChange({ spot: parsed.spot });
  };

  const otherWithSpot = (role: PinRole) => {
    if (role === "headquarters") return pins.some((p) => p.key !== pin.key && p.effRole === "headquarters" && p.effSpot);
    return false;
  };
  const replaces = pin.effRole !== pin.role && (
    (pin.effRole === "headquarters" && otherWithSpot("headquarters")) ||
    (pin.effRole === "where" && pin.effResource != null &&
      pins.some((p) => p.key !== pin.key && p.kind === "where" && p.effResource === pin.effResource && p.effSpot))
  );

  return (
    <div className="space-y-3 rounded-sm border border-line p-4" data-testid="pin-panel">
      <p className="font-medium text-ink">{pinLabel(pin, resources)}</p>

      <label className="block text-sm text-ink-2">
        <span className="mb-1 block">Role</span>
        <Select
          value={pin.effRole}
          disabled={fixed}
          onChange={(event) => {
            const role = event.target.value as PinRole;
            onChange(role === "where" ? { role, resourceId: pin.effResource ?? resources[0]?.id ?? null } : { role });
          }}
        >
          {(fixed ? [pin.role] : ROLE_OPTIONS).map((role) => (
            <option key={role} value={role}>{ROLE_NAMES[role]}</option>
          ))}
        </Select>
      </label>
      {fixed && (
        <p className="text-xs text-muted">
          {pin.kind === "head"
            ? "The business's own location. It applies to every listing in this workspace."
            : "The location of this villa, car or boat."}
        </p>
      )}

      {pin.effRole === "where" && !fixed && (
        <label className="block text-sm text-ink-2">
          <span className="mb-1 block">Which villa, car or boat</span>
          <Select value={pin.effResource ?? ""} onChange={(event) => onChange({ resourceId: Number(event.target.value) })}>
            <option value="" disabled>Choose one</option>
            {resources.map((res) => (
              <option key={res.id} value={res.id}>{res.name}</option>
            ))}
          </Select>
        </label>
      )}

      <label className="block text-sm text-ink-2">
        <span className="mb-1 block">Address</span>
        <input className={`${INPUT_CLASS} w-full`} value={pin.effAddress} onChange={(e) => onChange({ address: e.target.value })} />
      </label>

      <label className="block text-sm text-ink-2">
        <span className="mb-1 block">Latitude, Longitude</span>
        <input
          className={`${INPUT_CLASS} w-full`}
          value={coordText}
          placeholder="for example 18.33, -64.79"
          aria-invalid={coordError ? true : undefined}
          onChange={(e) => typeCoords(e.target.value)}
        />
      </label>
      {coordError && <p role="alert" className="text-sm text-danger">{coordError}</p>}

      {replaces && (
        <p className="text-sm text-ink-2">
          {pin.effRole === "headquarters"
            ? "The headquarters already has a pin. Saving replaces it."
            : "This villa, car or boat already has a pin. Saving replaces it."}
        </p>
      )}

      <div className="flex flex-wrap items-center gap-3">
        {pin.original && (
          <button
            type="button"
            className={buttonClass("secondary")}
            disabled={sameSpot(pin.effSpot, pin.original)}
            onClick={() => onChange({ spot: pin.original })}
          >
            Reset
          </button>
        )}
        <button type="button" className={buttonClass("secondary")} onClick={props.onRemove} disabled={fixed}>
          Remove pin
        </button>
      </div>
      {pin.original && (
        <p className="text-xs text-muted">Imported spot: {formatSpot(pin.original)}. Reset moves the pin back there.</p>
      )}
    </div>
  );
}

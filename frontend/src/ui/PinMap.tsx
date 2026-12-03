import { useEffect, useId, useRef, useState } from "react";
import mapboxgl from "mapbox-gl";
import "mapbox-gl/dist/mapbox-gl.css";
import { api, ApiError } from "../api";
import { tokenState } from "../mapToken";
import { buttonClass } from "./Button";
import { INPUT_CLASS } from "./Fields";
import { sameSpot, type Spot } from "./coords";

// The public Mapbox token from the .env file. Used only to draw the map; it is never printed.
export const MAPBOX_TOKEN: string = ((import.meta.env.VITE_MAPBOX_TOKEN as string | undefined) ?? "").trim();

export type PinRole = "headquarters" | "where" | "meeting_point" | "pickup" | "dropoff";

// One pin on the map. The label and colour say which role it has.
export type MapPin = {
  key: string;
  role: PinRole;
  label: string;
  spot: Spot | null;
  // Where the imported file first placed it. Shown faint for the selected pin, so it can be reset.
  original: Spot | null;
};

export const ROLE_NAMES: Record<PinRole, string> = {
  headquarters: "Headquarters",
  where: "Where it is",
  meeting_point: "Meeting point",
  pickup: "Pickup",
  dropoff: "Dropoff",
};

// Each role has its own colour, in both light and dark mode (the colour tokens are in index.css).
export const PIN_COLOUR: Record<PinRole, string> = {
  headquarters: "bg-pin-hq",
  where: "bg-pin-where",
  meeting_point: "bg-pin-meeting",
  pickup: "bg-pin-pickup",
  dropoff: "bg-pin-dropoff",
};

const STYLES = {
  light: "mapbox://styles/mapbox/light-v11",
  dark: "mapbox://styles/mapbox/dark-v11",
  satellite: "mapbox://styles/mapbox/satellite-streets-v12",
};
const WORLD: [number, number] = [0, 20];
const SEARCH_KEY = "nsa.mapSearch"; // "open" or "minimised", remembered in this browser

function readSearchOpen(): boolean {
  try {
    return window.localStorage.getItem(SEARCH_KEY) !== "minimised";
  } catch {
    return true;
  }
}

function writeSearchOpen(open: boolean): void {
  try {
    window.localStorage.setItem(SEARCH_KEY, open ? "open" : "minimised");
  } catch {
    // Private browsing can refuse storage; the choice then lasts only for this visit.
  }
}
const isDark = () => document.documentElement.classList.contains("dark");
const round = (value: number) => Math.round(value * 1e6) / 1e6;

function styleFor(satellite: boolean, dark: boolean): string {
  if (satellite) return STYLES.satellite;
  return dark ? STYLES.dark : STYLES.light;
}

// The shared map for a listing: every pin together, a legend, search, and the tools for moving a pin.
// Only the selected pin can be dragged. Clicking the map moves the selected pin. Nothing is saved here:
// the page that holds the pins decides when to save.
export function PinMap(props: {
  label: string;
  pins: MapPin[];
  selectedKey: string | null;
  onSelect: (key: string) => void;
  onMove: (key: string, spot: Spot) => void;
}) {
  const state = tokenState(MAPBOX_TOKEN);
  if (state !== "ok") {
    return (
      <p role="status" className="rounded-sm border border-line bg-glass-strong p-4 text-sm text-ink-2">
        {state === "missing"
          ? "The map is off because no Mapbox token is set. Add VITE_MAPBOX_TOKEN to the .env file in the project folder, then restart make dev. The pin list and the coordinate box still work."
          : "The map is off because VITE_MAPBOX_TOKEN is not a public token. A public token starts with pk. Check the .env file. The pin list and the coordinate box still work."}
      </p>
    );
  }
  return <MapCanvas {...props} />;
}

function MapCanvas(props: {
  label: string;
  pins: MapPin[];
  selectedKey: string | null;
  onSelect: (key: string) => void;
  onMove: (key: string, spot: Spot) => void;
}) {
  const { label, pins, selectedKey } = props;
  const box = useRef<HTMLDivElement>(null);
  const [map, setMap] = useState<mapboxgl.Map | null>(null);
  const markers = useRef<mapboxgl.Marker[]>([]);
  const [dark, setDark] = useState(isDark);
  const [satellite, setSatellite] = useState(false);
  const appliedStyle = useRef("");
  const [search, setSearch] = useState("");
  const [results, setResults] = useState<{ name: string; latitude: number; longitude: number }[]>([]);
  const [note, setNote] = useState("");
  const [searching, setSearching] = useState(false);
  const [searchOpen, setSearchOpen] = useState(readSearchOpen);
  const searchId = useId();
  const searchInput = useRef<HTMLInputElement>(null);
  const openButton = useRef<HTMLButtonElement>(null);
  const focusAfterChange = useRef<"input" | "button" | null>(null);
  const chooseSearch = (open: boolean, focus: "input" | "button") => {
    writeSearchOpen(open);
    focusAfterChange.current = focus;
    setSearchOpen(open);
  };
  // Move focus to the control the user just used, since the one they were on has gone.
  useEffect(() => {
    if (focusAfterChange.current === "input") searchInput.current?.focus();
    if (focusAfterChange.current === "button") openButton.current?.focus();
    focusAfterChange.current = null;
  }, [searchOpen]);

  // The handlers and the latest pins are read through refs, so the map's own events always see current values.
  const latest = useRef({ pins, selectedKey, onSelect: props.onSelect, onMove: props.onMove });
  latest.current = { pins, selectedKey, onSelect: props.onSelect, onMove: props.onMove };

  const selectedPin = pins.find((pin) => pin.key === selectedKey) ?? null;

  // Create the map once.
  useEffect(() => {
    if (!box.current) return;
    mapboxgl.accessToken = MAPBOX_TOKEN;
    const instance = new mapboxgl.Map({
      container: box.current,
      style: styleFor(false, isDark()),
      center: WORLD,
      zoom: 1.5,
      attributionControl: true,
    });
    // Zoom buttons go in the top-right corner, so the search box in the top-left never covers them.
    instance.addControl(new mapboxgl.NavigationControl({ showCompass: false }), "top-right");
    appliedStyle.current = styleFor(false, isDark());
    instance.on("click", (event) => {
      const target = event.originalEvent.target as HTMLElement | null;
      if (target?.closest("[data-pin], [data-pin-faint]")) return; // a click on a pin selects it, not the map
      const { selectedKey: chosen, onMove } = latest.current;
      if (chosen) onMove(chosen, { latitude: round(event.lngLat.lat), longitude: round(event.lngLat.lng) });
    });
    setMap(instance);
    return () => {
      markers.current = [];
      instance.remove();
    };
  }, []);

  // Follow the computer's or the page's mode, and switch to satellite when asked.
  useEffect(() => {
    const observer = new MutationObserver(() => setDark(isDark()));
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });
    return () => observer.disconnect();
  }, []);
  useEffect(() => {
    if (!map) return;
    const url = styleFor(satellite, dark);
    if (url === appliedStyle.current) return;
    appliedStyle.current = url;
    map.setStyle(url);
  }, [map, satellite, dark]);

  // Draw the pins. They are rebuilt whenever the pins, the selection or the mode changes; there are only a few.
  useEffect(() => {
    if (!map) return;
    markers.current.forEach((marker) => marker.remove());
    markers.current = [];
    for (const pin of pins) {
      if (pin.spot) {
        const selected = pin.key === selectedKey;
        const element = pinElement(pin, selected);
        element.addEventListener("click", (event) => {
          event.stopPropagation();
          latest.current.onSelect(pin.key);
        });
        const marker = new mapboxgl.Marker({ element, draggable: selected, anchor: "left", offset: [-8, 0] })
          .setLngLat([pin.spot.longitude, pin.spot.latitude])
          .addTo(map);
        marker.on("dragend", () => {
          const at = marker.getLngLat();
          latest.current.onMove(pin.key, { latitude: round(at.lat), longitude: round(at.lng) });
        });
        markers.current.push(marker);
      }
    }
    if (selectedPin?.original && !sameSpot(selectedPin.original, selectedPin.spot)) {
      const faint = document.createElement("div");
      faint.dataset.pinFaint = "1";
      faint.title = "Imported spot";
      faint.className = "flex items-center gap-1 opacity-60";
      const ring = document.createElement("span");
      ring.className = "h-4 w-4 rounded-full border-2 border-dashed border-ink-2";
      const text = document.createElement("span");
      text.className = "rounded-sm bg-surface px-2 py-1 text-xs text-ink-2 shadow-raised";
      text.textContent = "Imported spot";
      faint.append(ring, text);
      const marker = new mapboxgl.Marker({ element: faint, anchor: "left", offset: [-8, 0] })
        .setLngLat([selectedPin.original.longitude, selectedPin.original.latitude])
        .addTo(map);
      markers.current.push(marker);
    }
  }, [map, pins, selectedKey, selectedPin]);

  const placed = pins.filter((pin) => pin.spot);
  const zoomToPin = () => {
    if (!map || !selectedPin?.spot) return;
    map.easeTo({ center: [selectedPin.spot.longitude, selectedPin.spot.latitude], zoom: 15, duration: 400 });
  };
  const zoomToAll = () => fitPins(map, placed);
  const dropHere = () => {
    if (!map || !selectedKey) return;
    const centre = map.getCenter();
    props.onMove(selectedKey, { latitude: round(centre.lat), longitude: round(centre.lng) });
  };
  // The first view shows every pin, so pins close together are not drawn on top of each other.
  const firstView = useRef(true);
  useEffect(() => {
    if (!map || !firstView.current) return;
    firstView.current = false;
    fitPins(map, latest.current.pins.filter((pin) => pin.spot));
  }, [map]);

  function fitPins(target: mapboxgl.Map | null, shown: MapPin[]) {
    if (!target) return;
    if (shown.length === 0) {
      target.easeTo({ center: WORLD, zoom: 1.5, duration: 400 });
    } else if (shown.length === 1) {
      const only = shown[0].spot!;
      target.easeTo({ center: [only.longitude, only.latitude], zoom: 14, duration: 400 });
    } else {
      const lons = shown.map((pin) => pin.spot!.longitude);
      const lats = shown.map((pin) => pin.spot!.latitude);
      target.fitBounds([[Math.min(...lons), Math.min(...lats)], [Math.max(...lons), Math.max(...lats)]], {
        padding: 60,
        maxZoom: 15,
        duration: 400,
      });
    }
  }
  const runSearch = async () => {
    setSearching(true);
    setNote("");
    setResults([]);
    try {
      const found = await api.get<{ results: { name: string; latitude: number; longitude: number }[] }>(
        `/api/geocode?q=${encodeURIComponent(search)}`,
      );
      setResults(found.results);
      if (found.results.length === 0) setNote("No match found. Try a fuller address, or type the coordinates.");
    } catch (problem) {
      setNote(problem instanceof ApiError ? problem.message : "The address search did not work. Try again.");
    } finally {
      setSearching(false);
    }
  };
  const pickResult = (result: { name: string; latitude: number; longitude: number }) => {
    if (!selectedKey) {
      setNote("Select a pin first, then pick the place for it.");
      return;
    }
    props.onMove(selectedKey, { latitude: result.latitude, longitude: result.longitude });
    setResults([]);
    setNote("");
    map?.easeTo({ center: [result.longitude, result.latitude], zoom: 15, duration: 400 });
  };

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <div role="group" aria-label="Map style" className="inline-flex rounded-sm border border-line p-1">
          <button type="button" aria-pressed={!satellite} onClick={() => setSatellite(false)}
            className={`rounded-sm px-3 py-1 text-sm ${!satellite ? "bg-accent-soft font-medium text-ink" : "text-ink-2"}`}>
            Street
          </button>
          <button type="button" aria-pressed={satellite} onClick={() => setSatellite(true)}
            className={`rounded-sm px-3 py-1 text-sm ${satellite ? "bg-accent-soft font-medium text-ink" : "text-ink-2"}`}>
            Satellite
          </button>
        </div>
        <button type="button" className={buttonClass("secondary")} disabled={!selectedPin?.spot} onClick={zoomToPin}>
          Zoom to pin
        </button>
        <button type="button" className={buttonClass("secondary")} disabled={placed.length === 0} onClick={zoomToAll}>
          Zoom to all
        </button>
        <button type="button" className={buttonClass("secondary")} disabled={!selectedKey} onClick={dropHere}>
          Drop pin here
        </button>
      </div>

      <div role="region" aria-label={`Map: ${label}`} className="relative h-80 overflow-hidden rounded-sm border border-line">
        <div ref={box} className="h-full w-full" />
        {searchOpen ? (
          <form
            className="absolute left-3 top-3 w-72 max-w-full rounded-sm border border-line bg-surface p-3 shadow-raised"
            onSubmit={(event) => {
              event.preventDefault();
              void runSearch();
            }}
          >
            <div className="mb-2 flex items-center justify-between gap-2">
              <label htmlFor={searchId} className="text-xs font-medium text-ink">Search an address</label>
              <button
                type="button"
                aria-label="Minimise search"
                title="Minimise search"
                onClick={() => chooseSearch(false, "button")}
                className="inline-flex h-8 w-8 items-center justify-center rounded-pill text-ink-2 hover:bg-glass"
              >
                <svg aria-hidden="true" viewBox="0 0 24 24" className="h-4 w-4 fill-none stroke-current stroke-2">
                  <path d="M6 6l12 12M18 6L6 18" />
                </svg>
              </button>
            </div>
            <div className="flex gap-2">
              <input
                id={searchId}
                ref={searchInput}
                className={`${INPUT_CLASS} min-w-0 flex-1`}
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
              <button type="submit" className={buttonClass("secondary")} disabled={searching || search.trim() === ""}>
                {searching ? "…" : "Search"}
              </button>
            </div>
            {note && <p role="status" className="mt-2 text-xs text-ink-2">{note}</p>}
            {results.length > 0 && (
              <ul className="mt-2 max-h-32 space-y-1 overflow-y-auto" aria-label="Search results">
                {results.map((result) => (
                  <li key={`${result.latitude},${result.longitude}`}>
                    <button
                      type="button"
                      title={result.name}
                      onClick={() => pickResult(result)}
                      className="w-full rounded-sm px-2 py-1 text-left text-xs text-ink hover:bg-glass"
                    >
                      Use: {result.name}
                    </button>
                  </li>
                ))}
              </ul>
            )}
            <p className="mt-2 text-xs text-muted">Free OpenStreetMap search.</p>
          </form>
        ) : (
          <button
            type="button"
            ref={openButton}
            aria-label="Open map search"
            aria-expanded={false}
            title="Search an address"
            onClick={() => chooseSearch(true, "input")}
            className="absolute left-3 top-3 inline-flex h-10 w-10 items-center justify-center rounded-pill border border-line bg-surface text-ink shadow-raised"
          >
            <svg aria-hidden="true" viewBox="0 0 24 24" className="h-4 w-4 fill-none stroke-current stroke-2">
              <circle cx="11" cy="11" r="7" />
              <path d="M21 21l-4.3-4.3" />
            </svg>
          </button>
        )}
      </div>

      <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink-2" aria-label="Map legend">
        {(Object.keys(ROLE_NAMES) as PinRole[]).map((role) => (
          <li key={role} className="flex items-center gap-2">
            <span aria-hidden="true" className={`h-3 w-3 rounded-full ${PIN_COLOUR[role]}`} />
            {ROLE_NAMES[role]}
          </li>
        ))}
      </ul>
      <p className="text-sm text-muted">
        {selectedPin
          ? "Drag the selected pin, or click the map to move it. Changes are kept until you press Save location."
          : "Select a pin in the list or on the map. Then drag it, click the map, or type its coordinates."}
      </p>
    </div>
  );
}

// A pin: a coloured dot with its role written beside it. The selected pin has a ring.
function pinElement(pin: MapPin, selected: boolean): HTMLElement {
  const element = document.createElement("div");
  element.dataset.pin = pin.key;
  element.title = pin.label;
  element.className = "flex cursor-pointer items-center gap-1";
  const dot = document.createElement("span");
  dot.className = `h-4 w-4 rounded-full border-2 border-surface shadow-raised ${PIN_COLOUR[pin.role]}${
    selected ? " ring-2 ring-accent" : ""
  }`;
  const text = document.createElement("span");
  text.className = "rounded-sm bg-surface px-2 py-1 text-xs font-medium text-ink shadow-raised";
  text.textContent = pin.label;
  element.append(dot, text);
  return element;
}

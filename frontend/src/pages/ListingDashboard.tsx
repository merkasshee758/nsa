import { useState, type CSSProperties, type ReactNode } from "react";
import { DndContext, KeyboardSensor, PointerSensor, closestCenter, useSensor, useSensors, type DragEndEvent } from "@dnd-kit/core";
import { SortableContext, arrayMove, rectSortingStrategy, sortableKeyboardCoordinates, useSortable } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import { CheckItem, Room, ListingDetail, WorkspaceListing } from "../types";
import { buttonClass, GLASS, percent, Tag, type Tone } from "../ui";
import { SECTIONS, STATUS_TEXT, TileState, TileStatus, nextToDo, tileState } from "./listingSections";

// Red under 50%, amber from 50% to 99%, green once the listing is ready. Deep enough to read on pastel.
export function ringColour(score: number | null, ready: boolean): string {
  if (ready) return "stroke-success";
  if (score === null || score < 50) return "stroke-danger";
  return "stroke-warn";
}

const TONE: Record<TileStatus, Tone> = {
  done: "good",
  partly: "warn",
  missing: "neutral",
  fix: "bad",
  not_needed: "neutral",
};

// The sections that can be arranged and hidden. The score ring itself is always shown.
export const TILE_IDS: string[] = SECTIONS.map((s) => s.id);

export interface DashboardLayout {
  order: string[];
  hidden: string[];
}

export const LAYOUT_KEY = "nsa.dashboardLayout";

// Every section, in the saved order; sections that are new since the layout was saved go at the end.
export function mergeLayout(saved: Partial<DashboardLayout> | null): DashboardLayout {
  const known = new Set(TILE_IDS);
  const order = (saved?.order ?? []).filter((id) => known.has(id));
  for (const id of TILE_IDS) if (!order.includes(id)) order.push(id);
  const hidden = (saved?.hidden ?? []).filter((id) => known.has(id));
  return { order, hidden };
}

export function readLayout(): DashboardLayout {
  try {
    return mergeLayout(JSON.parse(window.localStorage.getItem(LAYOUT_KEY) ?? "null"));
  } catch {
    return mergeLayout(null);
  }
}

function writeLayout(layout: DashboardLayout): void {
  try {
    window.localStorage.setItem(LAYOUT_KEY, JSON.stringify(layout));
  } catch {
    // Private browsing can refuse storage; the layout then lasts only for this visit.
  }
}

// The one main number on each tile: the figure that matters most for that section.
function metricFor(id: string, detail: ListingDetail, state: TileState): string {
  if (id === "links") return resourceSummary(detail);
  if (id === "photos") return plural(detail.photos.filter((p) => p.permission === "allowed").length, "allowed photo");
  if (id === "pricing") return plural(detail.rules.filter((r) => r.type === "pricing").length, "rate");
  if (id === "rooms") return plural(countRooms(detail.resources), "space");
  return `${state.passed} of ${state.total}`;
}

// What the listing uses, counted by type: "1 villa", or "1 boat, 1 captain".
export function resourceSummary(detail: ListingDetail): string {
  const counts = new Map<string, number>();
  for (const resource of detail.locations.resources) {
    const label = (resource.subkind ?? resource.kind ?? "resource").replace(/_/g, " ");
    counts.set(label, (counts.get(label) ?? 0) + 1);
  }
  if (counts.size === 0) return detail.links.length === 0 ? "Nothing linked" : plural(detail.links.length, "link");
  return [...counts].map(([label, n]) => plural(n, label)).join(", ");
}

function plural(count: number, word: string): string {
  return `${count} ${count === 1 ? word : `${word}s`}`;
}

// Rooms and spaces inside buildings (the buildings themselves are not counted).
export function countRooms(nodes: Room[]): number {
  return nodes.reduce((sum, node) => sum + node.rooms.length + countRooms(node.rooms), 0);
}

// A round meter for a score from 0 to 100. The children sit in the middle.
export function ScoreRing(props: { score: number | null; ready: boolean; size: number; children?: ReactNode }) {
  const { score, ready, size, children } = props;
  const radius = 90;
  const circumference = 2 * Math.PI * radius;
  const shown = Math.max(0, Math.min(100, score ?? 0));
  return (
    <div className="relative shrink-0" style={{ width: size, height: size }}>
      <svg viewBox="0 0 220 220" className="h-full w-full -rotate-90" role="img" aria-label={`Score ${percent(score)}`}>
        <circle cx="110" cy="110" r={radius} fill="none" className="stroke-track" strokeWidth="16" />
        <circle
          cx="110"
          cy="110"
          r={radius}
          fill="none"
          className={ringColour(score, ready)}
          strokeWidth="16"
          strokeLinecap="round"
          strokeDasharray={circumference}
          strokeDashoffset={circumference * (1 - shown / 100)}
        />
      </svg>
      <div className="absolute inset-0 flex items-center justify-center text-sm font-semibold">
        {children ?? percent(score)}
      </div>
    </div>
  );
}

// A card that can be dragged. Only the ⠿ handle drags, so the card's link still works.
function Draggable(props: { id: string; title: string; className: string; children: ReactNode }) {
  const { id, title, className, children } = props;
  const { attributes, listeners, setNodeRef, setActivatorNodeRef, transform, transition, isDragging } = useSortable({ id });
  const style: CSSProperties = { transform: CSS.Transform.toString(transform), transition, zIndex: isDragging ? 10 : undefined };
  return (
    <div
      ref={setNodeRef}
      style={style}
      data-testid={`card-${id}`}
      className={`relative flex flex-col rounded-md border border-glass-line bg-glass shadow-raised backdrop-blur-md ${
        isDragging ? "opacity-80" : ""
      } ${className}`}
    >
      {children}
      <button
        ref={setActivatorNodeRef}
        type="button"
        aria-label={`Move ${title}`}
        title="Drag to move (or focus and use the arrow keys)"
        className="absolute right-1 top-1 flex h-6 w-6 cursor-grab touch-none items-center justify-center rounded-sm text-sm leading-none hover:bg-glass focus:outline-none focus-visible:ring-2 focus-visible:ring-accent active:cursor-grabbing"
        {...attributes}
        {...listeners}
      >
        ⠿
      </button>
    </div>
  );
}

// One fixed-height tile: the title, one main number, and the status as a tag with the warning count.
// Warning text is not shown here; it appears when the section is opened.
function Tile(props: { id: string; title: string; state: TileState; metric: string; href: string }) {
  const { id, title, state, metric, href } = props;
  const warnings = state.fixes.length;
  return (
    <a
      href={href}
      data-testid={`tile-${id}`}
      aria-label={`${title}: ${STATUS_TEXT[state.status]}, ${state.passed} of ${state.total} items`}
      className="flex h-full min-w-0 flex-col justify-between gap-1 rounded-md p-2 pr-8 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
    >
      <span className="break-words text-sm font-medium leading-tight text-ink">{title}</span>
      <span data-testid={`tile-${id}-count`} className="break-words text-base font-medium leading-tight text-ink">
        {state.total === 0 && id !== "links" ? "None needed" : metric}
      </span>
      <span className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-ink-2">
        <span data-testid={`tile-${id}-status`}>
          <Tag tone={TONE[state.status]}>{STATUS_TEXT[state.status]}</Tag>
        </span>
        {warnings > 0 && (
          <span className="font-medium text-danger">· {id === "links" ? `${warnings} broken ${warnings === 1 ? "link" : "links"}` : plural(warnings, "warning")}</span>
        )}
      </span>
    </a>
  );
}

// The section a missing item belongs to, so the button can take the user straight there.
function sectionForNext(checks: CheckItem[], next: string | null): string | null {
  if (!next) return null;
  const item = checks.find((c) => c.required && !c.passed && c.missing === next) ?? checks.find((c) => !c.passed && c.missing === next);
  if (!item) return null;
  return SECTIONS.find((s) => s.keys.includes(item.key))?.id ?? null;
}

export function ListingDashboard(props: { detail: ListingDetail; siblings: WorkspaceListing[]; banner: ReactNode }) {
  const { detail, siblings, banner } = props;
  const [layout, setLayout] = useState<DashboardLayout>(readLayout);
  const [customising, setCustomising] = useState(false);
  const next = nextToDo(detail.required_missing, detail.missing);
  const nextSection = sectionForNext(detail.checks, next);
  const visible = layout.order.filter((id) => !layout.hidden.includes(id));
  const ready = detail.status === "ready";
  const requiredTotal = detail.checks.filter((c) => c.required).length;

  const change = (next: DashboardLayout) => {
    setLayout(next);
    writeLayout(next);
  };
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  );
  const onDragEnd = (event: DragEndEvent) => {
    const { active, over } = event;
    if (!over || active.id === over.id) return;
    const from = layout.order.indexOf(String(active.id));
    const to = layout.order.indexOf(String(over.id));
    if (from < 0 || to < 0) return;
    change({ ...layout, order: arrayMove(layout.order, from, to) });
  };
  const setShown = (id: string, shown: boolean) =>
    change({ ...layout, hidden: shown ? layout.hidden.filter((h) => h !== id) : [...layout.hidden, id] });

  const tileFor = (id: string) => {
    const def = SECTIONS.find((s) => s.id === id)!;
    const state = tileState(def, detail.checks, detail.fixes, detail.links);
    return (
      <Draggable key={id} id={id} title={def.title} className="h-30 min-w-0">
        <Tile id={id} title={def.title} state={state} metric={metricFor(id, detail, state)} href={`#/listing/${detail.id}/${id}`} />
      </Draggable>
    );
  };

  return (
    <div className="space-y-4">
      {banner && <div className="min-w-0">{banner}</div>}

      {customising && (
        <div className="rounded-md border border-glass-line bg-glass p-5 backdrop-blur-md" data-testid="layout-panel">
          <p className="mb-3 text-sm">Show or hide each part. Drag a tile by its ⠿ handle to move it. The tiles fill the grid in the order you set. The layout is kept in this browser.</p>
          <div className="flex flex-wrap gap-x-6 gap-y-3">
            {layout.order.map((id) => (
              <label key={id} className="flex items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  className="h-4 w-4 ring-accent"
                  checked={!layout.hidden.includes(id)}
                  onChange={(e) => setShown(id, e.target.checked)}
                />
                {SECTIONS.find((s) => s.id === id)!.title}
              </label>
            ))}
          </div>
          <button type="button" className="mt-4 text-sm font-medium underline" onClick={() => change(mergeLayout(null))}>
            Reset layout
          </button>
        </div>
      )}

      {/* The summary on the left (above the tiles on narrow screens); the section tiles on the right. */}
      <div className="flex flex-col gap-4 xl:flex-row xl:items-start">
        <section data-testid="summary-card" className={`flex w-full flex-col items-center gap-3 p-5 xl:w-80 xl:shrink-0 ${GLASS}`}>
          <div className="flex flex-col items-center gap-1">
            <ScoreRing score={detail.score} ready={ready} size={140}>
              <span data-testid="ring-score" className="text-2xl font-light">
                {percent(detail.score)}
              </span>
            </ScoreRing>
            <span className="text-xs text-ink-2">Overall completeness</span>
          </div>
          <p data-testid="required-count" className="text-center text-sm">
            {detail.required_missing.length} of {requiredTotal} required items missing
          </p>
          <div className="w-full border-t border-glass-line pt-3">
            <p className="text-xs font-medium uppercase tracking-widest text-ink-2">Next to do</p>
            <p data-testid="next-to-do" className="mt-1 text-base font-medium leading-snug text-ink">
              {next ?? "Nothing left to do"}
            </p>
            <div className="mt-3">
              {nextSection ? (
                <a href={`#/listing/${detail.id}/${nextSection}`} data-testid="next-action" className={buttonClass("primary")}>
                  Open {SECTIONS.find((s) => s.id === nextSection)!.title}
                </a>
              ) : (
                <span className={buttonClass("secondary")}>Nothing to open</span>
              )}
            </div>
          </div>
        </section>

        <div className="min-w-0 flex-1 @container">
          <div className="mb-2 flex items-center justify-between gap-3">
            <h2 className="text-sm font-medium text-ink-2">Sections</h2>
            <button
              type="button"
              aria-expanded={customising}
              onClick={() => setCustomising(!customising)}
              className="rounded-pill border border-glass-line bg-glass px-4 py-1 text-sm font-medium backdrop-blur hover:bg-glass-strong"
            >
              Customise layout
            </button>
          </div>
          {/* Two columns on a narrow card, three in the middle, four when there is room. */}
          <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={onDragEnd}>
            <SortableContext items={visible} strategy={rectSortingStrategy}>
              <div className="grid grid-cols-2 gap-3 @lg:grid-cols-3 @3xl:grid-cols-4">{visible.map((id) => tileFor(id))}</div>
            </SortableContext>
          </DndContext>
        </div>
      </div>

      <div className="rounded-md border border-glass-line bg-glass p-4 backdrop-blur-md">
        <h2 className="mb-3 text-sm font-medium">Other listings in this workspace</h2>
        <ul className="flex gap-3 overflow-x-auto pb-1">
          {siblings.map((other) => (
            <li key={other.id} className="shrink-0">
              <a
                href={`#/listing/${other.id}`}
                aria-current={other.id === detail.id ? "true" : undefined}
                className={`flex items-center gap-3 rounded-pill border px-4 py-2 text-sm ${
                  other.id === detail.id ? "border-accent bg-glass-strong" : "border-glass-line bg-glass hover:bg-glass-strong"
                }`}
              >
                <span className="font-medium">{other.name}</span>
                <span>{percent(other.score)}</span>
              </a>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

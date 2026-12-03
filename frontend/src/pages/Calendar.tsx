import { Select } from "../ui";
import { type PointerEvent as ReactPointerEvent, useEffect, useState } from "react";

// One day as the calendar shows it. The price and where it comes from are worked out by the server.
export interface CalendarDay {
  date: string;
  price: string | null;
  source: "default" | "weekend" | "season" | "dates" | null;
  rule_id: number | null;
  blocked: boolean;
  past: boolean;
  warning: boolean;
  cancellation: string | null;
  weekly: { amount: string; count: number; start: string; end: string } | null;
}

// A price rule as the calendar reads it.
export interface PricedRule {
  id: number;
  link_id: number;
  name: string;
  amount: string | null;
  frequency: string | null;
  min_days: number | null;
  max_days: number | null;
  days: string | null;
  start: string | null;
  end: string | null;
}

export interface CalendarMonthData {
  year: number;
  month: number;
  today: string;
  unit: string;
  days: CalendarDay[];
  default: PricedRule | null;
  weekend: PricedRule | null;
  seasons: (PricedRule & { color: number })[];
  dates: PricedRule[];
  weekly: PricedRule[];
  stay_prices: PricedRule[];
  stay: { min_days: number | null; max_days: number | null } | null;
  blocks: { link_id: number; id: number; start: string; end: string }[];
  cancellations: { link_id: number; id: number; level: string; start: string; end: string }[];
}

// Soft colours for seasons, in the order they start. The thin line on a day shows its season.
export const SEASON_COLOURS = ["bg-season-1", "bg-season-2", "bg-season-3", "bg-season-4", "bg-season-5", "bg-season-6"];

const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const pad = (n: number) => String(n).padStart(2, "0");

// The days from one day to another, inclusive, in either order.
export function daysBetween(a: string, b: string): string[] {
  const [first, last] = a <= b ? [a, b] : [b, a];
  const out: string[] = [];
  const [y, m, d] = first.split("-").map(Number);
  const cursor = new Date(y, m - 1, d);
  for (let i = 0; i < 400; i++) {
    const day = `${cursor.getFullYear()}-${pad(cursor.getMonth() + 1)}-${pad(cursor.getDate())}`;
    out.push(day);
    if (day === last) break;
    cursor.setDate(cursor.getDate() + 1);
  }
  return out;
}

// "Mar 23" or "Mar 23 – 26" or "Mar 30 – Apr 2".
export function rangeText(start: string, end: string): string {
  const a = new Date(`${start}T12:00:00`);
  const b = new Date(`${end}T12:00:00`);
  const short = (d: Date) => d.toLocaleDateString("en-US", { month: "short", day: "numeric" });
  if (start === end) return short(a);
  if (a.getMonth() === b.getMonth()) return `${short(a)} – ${b.getDate()}`;
  return `${short(a)} – ${short(b)}`;
}

// Whole dollars show without cents; other amounts keep two decimals.
export function money(amount: string | null): string {
  if (amount == null) return "No price";
  const n = Number(amount);
  return n.toLocaleString("en-US", { style: "currency", currency: "USD", minimumFractionDigits: 0, maximumFractionDigits: 2 });
}

// The month grid: the date and the final price in each day. Click, Shift-click or drag to choose days.
export function MonthGrid(props: {
  data: CalendarMonthData;
  selected: string[];
  onPick: (day: string, extend: boolean) => void;
  onDrag: (day: string) => void;
  onMove: (year: number, month: number) => void;
}) {
  const { data, selected, onPick, onDrag, onMove } = props;
  const [dragging, setDragging] = useState(false);

  useEffect(() => {
    const stop = () => setDragging(false);
    window.addEventListener("pointerup", stop);
    return () => window.removeEventListener("pointerup", stop);
  }, []);

  const first = new Date(data.year, data.month - 1, 1);
  const count = new Date(data.year, data.month, 0).getDate();
  const cells: (CalendarDay | null)[] = [];
  for (let i = 0; i < first.getDay(); i++) cells.push(null);
  for (let d = 0; d < count; d++) cells.push(data.days[d]);
  const monthName = first.toLocaleDateString("en-US", { month: "long", year: "numeric" });
  // A weekly rate's colour: one per distinct date range, in order.
  const weeklyKeys = [...new Set(data.weekly.map((w) => `${w.start}|${w.end}`))].sort();
  const weeklyColour = (start: string, end: string) => SEASON_COLOURS[Math.max(0, weeklyKeys.indexOf(`${start}|${end}`)) % SEASON_COLOURS.length];
  const colourOf = (ruleId: number | null) => {
    const season = data.seasons.find((s) => s.id === ruleId);
    return season ? SEASON_COLOURS[season.color % SEASON_COLOURS.length] : null;
  };

  // A dropdown of the months around the one shown.
  const options: { value: string; label: string; year: number; month: number }[] = [];
  for (let k = -12; k <= 12; k++) {
    const d = new Date(data.year, data.month - 1 + k, 1);
    options.push({
      value: `${d.getFullYear()}-${d.getMonth() + 1}`,
      label: d.toLocaleDateString("en-US", { month: "long", year: "numeric" }),
      year: d.getFullYear(),
      month: d.getMonth() + 1,
    });
  }

  const shift = (k: number) => {
    const d = new Date(data.year, data.month - 1 + k, 1);
    onMove(d.getFullYear(), d.getMonth() + 1);
  };

  return (
    <div data-testid="calendar">
      <div className="mb-4 flex items-center gap-3">
        <Select
          aria-label="Month"
          className="text-base font-semibold"
          value={`${data.year}-${data.month}`}
          onChange={(e) => {
            const picked = options.find((o) => o.value === e.target.value);
            if (picked) onMove(picked.year, picked.month);
          }}
        >
          {options.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </Select>
        <button className="rounded-pill border border-line bg-glass-strong px-3 py-1 text-ink-2 hover:bg-glass-strong" onClick={() => shift(-1)} aria-label="Previous month">
          ‹
        </button>
        <button className="rounded-pill border border-line bg-glass-strong px-3 py-1 text-ink-2 hover:bg-glass-strong" onClick={() => shift(1)} aria-label="Next month">
          ›
        </button>
        <span className="sr-only">{monthName}</span>
      </div>

      <div className="grid grid-cols-7 gap-2 pb-1 text-center text-xs uppercase tracking-wide text-muted">
        {WEEKDAYS.map((w) => (
          <div key={w}>{w}</div>
        ))}
      </div>
      <div className="grid select-none grid-cols-7 gap-2" role="grid" aria-label={monthName}>
        {cells.map((day, index) => {
          if (day === null) return <div key={`blank-${index}`} />;
          const isSelected = selected.includes(day.date);
          const season = colourOf(day.source === "season" || day.source === "dates" ? day.rule_id : null);
          const lineColour = day.source === "dates" ? "bg-muted" : season;
          const priceClass = isSelected
            ? "font-semibold text-ink"
            : day.source === "default" || day.source === null
              ? "text-muted"
              : "font-semibold text-ink";
          return (
            <button
              key={day.date}
              type="button"
              data-day={day.date}
              data-source={day.source ?? "none"}
              data-blocked={day.blocked ? "yes" : undefined}
              data-past={day.past ? "yes" : undefined}
              aria-pressed={isSelected}
              aria-label={`${day.date}${day.price ? `, ${money(day.price)}` : day.weekly ? `, ${money(day.weekly.amount)} a week` : ", no price"}${day.blocked ? ", blocked" : ""}`}
              onPointerDown={(event: ReactPointerEvent) => {
                setDragging(true);
                onPick(day.date, event.shiftKey);
              }}
              onPointerEnter={() => {
                if (dragging) onDrag(day.date);
              }}
              className={`relative flex min-h-18 flex-col justify-between rounded-md border p-2 text-left text-sm shadow-glass transition ${
                isSelected
                  ? "border-accent bg-accent-soft"
                  : day.blocked
                    ? "border-line bg-track"
                    : "border-glass-line bg-glass-strong hover:border-line"
              } ${day.past && !isSelected ? "opacity-45" : ""}`}
            >
              {lineColour && !isSelected && (
                <span aria-hidden="true" data-line={lineColour} className={`absolute inset-x-0 top-0 h-1 rounded-t-md ${lineColour}`} />
              )}
              <span className="flex items-start justify-between gap-1 text-ink">
                <span className="font-medium">{Number(day.date.slice(8))}</span>
                <span className="flex gap-1">
                  {day.warning && (
                    <span title="Two prices cover this day at the same level. Check the seasons." className="text-warn" aria-label="Warning">
                      !
                    </span>
                  )}
                  {day.cancellation && (
                    <span title={`Cancellation for these dates: ${day.cancellation}`} className="rounded bg-glass-strong px-1 text-xs capitalize text-ink-2">
                      {day.cancellation}
                    </span>
                  )}
                </span>
              </span>
              <span className={`text-right ${priceClass} ${day.blocked && !isSelected ? "line-through" : ""}`}>
                {day.price ? (
                  money(day.price)
                ) : day.weekly ? (
                  // Weekly only: the weekly price, never divided into nights.
                  <span
                    className="inline-block rounded-sm px-2 py-1 font-semibold text-ink"
                    style={{ background: weeklyColour(day.weekly.start, day.weekly.end) }}
                    data-testid="weekly-day"
                  >
                    {day.weekly.count > 1 ? "from " : ""}
                    {money(day.weekly.amount)}/wk
                  </span>
                ) : (
                  "—"
                )}
              </span>
            </button>
          );
        })}
      </div>
      <p className="mt-3 text-xs text-muted">Click a day, Shift-click for a range, or drag across days. Grey prices come from the default price.</p>
    </div>
  );
}

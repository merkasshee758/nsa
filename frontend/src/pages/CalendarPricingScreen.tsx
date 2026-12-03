import { type ReactNode, useEffect, useMemo, useState } from "react";
import { api } from "../api";
import { buttonClass, Card, Field, INPUT_CLASS, Select, TextField } from "../ui";
import { ListingDetail, RuleLink } from "../types";
import { priceLine } from "./labels";
import { AvailabilitySettings } from "./AvailabilityScreen";
import { CalendarMonthData, MonthGrid, PricedRule, SEASON_COLOURS, daysBetween, money, rangeText } from "./Calendar";
import { ExtraFeesPanel } from "./PricingScreen";

type Send = (method: string, url: string, body?: unknown, what?: string) => Promise<boolean>;

interface WorkspaceCard {
  id: number;
  name: string;
  cover_url: string | null;
}

// The options for a cancellation policy for certain dates. The explanations are the usual refund rules;
// Tony should confirm they match the team's wording.
export const CANCELLATION_OPTIONS: { value: string; label: string; text: string }[] = [
  { value: "flexible", label: "Flexible", text: "Full refund if the guest cancels at least 1 day before check-in." },
  { value: "moderate", label: "Moderate", text: "Full refund if the guest cancels at least 5 days before check-in. Half back up to 1 day before." },
  { value: "strict", label: "Strict", text: "Half refund if the guest cancels at least 7 days before check-in. No refund after that." },
];

type Panel = "overview" | "dates" | "custom" | "cancellation";

// One summary row that opens when clicked (Airbnb's settings rows).
function Accordion(props: { title: string; summary: string; children: ReactNode; testId: string; open: boolean; onToggle: () => void }) {
  const { open } = props;
  return (
    <div className="border-b border-glass-line py-4" data-testid={props.testId}>
      <button className="flex w-full items-center justify-between text-left" onClick={props.onToggle} aria-expanded={open}>
        <span>
          <span className="block font-semibold text-ink">{props.title}</span>
          <span className="block text-sm text-muted">{props.summary}</span>
        </span>
        <span className="text-xl text-muted">{open ? "–" : "›"}</span>
      </button>
      {open && <div className="mt-4">{props.children}</div>}
    </div>
  );
}


// The right-hand panel. Its content changes with what is selected: nothing, days, custom settings, or cancellation.
export function CalendarPricingScreen(props: { detail: ListingDetail; base: string; send: Send }) {
  const { detail, base, send } = props;
  const [openRow, setOpenRow] = useState<string | null>(null);
  const rowProps = (id: string) => ({ open: openRow === id, onToggle: () => setOpenRow(openRow === id ? null : id) });
  const today = new Date();
  const [shown, setShown] = useState({ year: today.getFullYear(), month: today.getMonth() + 1 });
  const [data, setData] = useState<CalendarMonthData | null>(null);
  const [version, setVersion] = useState(0);
  const [anchor, setAnchor] = useState<string | null>(null);
  const [current, setCurrent] = useState<string | null>(null);
  const [panel, setPanel] = useState<Panel>("overview");
  const [message, setMessage] = useState("");

  useEffect(() => {
    void api
      .get<CalendarMonthData>(`${base}/calendar?year=${shown.year}&month=${shown.month}`)
      .then((month) => {
        setData(month);
        setMessage("");
      })
      .catch((problem: Error) => setMessage(problem.message));
  }, [base, shown.year, shown.month, version]);

  const selected = useMemo(() => (anchor && current ? daysBetween(anchor, current) : []), [anchor, current]);
  const start = selected.length ? selected[0] : null;
  const end = selected.length ? selected[selected.length - 1] : null;

  // Choosing days: a click starts a selection, Shift-click or a drag extends it.
  const pick = (day: string, extend: boolean) => {
    if (extend && anchor) {
      setCurrent(day);
    } else {
      setAnchor(day);
      setCurrent(day);
      setPanel("dates");
    }
  };
  const drag = (day: string) => setCurrent(day);
  const clear = () => {
    setAnchor(null);
    setCurrent(null);
    setPanel("overview");
  };

  // Saves from the panels also read the month again, so the rates and seasons shown are the saved ones.
  const saveAndReload: Send = async (method, url, body, what) => {
    const ok = await send(method, url, body, what);
    if (ok) setVersion((n) => n + 1);
    return ok;
  };

  // Every change goes through the server, then the month is read again.
  const change = async (what: string, values: Record<string, unknown>) => {
    const ok = await send("POST", `${base}/calendar/change`, { action: what, ...values }, "price");
    if (ok) setVersion((n) => n + 1);
    return ok;
  };

  if (!data) {
    return <p className="text-sm text-muted">{message || "Loading the calendar…"}</p>;
  }

  const rates = data.days;
  const selectedDays = rates.filter((d) => selected.includes(d.date));
  const allBlocked = selectedDays.length > 0 && selectedDays.every((d) => d.blocked);
  const samePrice = selectedDays.length > 0 && selectedDays.every((d) => d.price === selectedDays[0].price)
    ? selectedDays[0].price
    : null;
  const exactDates = start && end ? data.dates.find((p) => p.start === start && p.end === end) ?? null : null;
  const blocksHere = data.blocks.filter((b) => start && end && b.start <= end && b.end >= start);
  const cancellationHere = data.cancellations.find((c) => start && end && c.start <= end && c.end >= start) ?? null;
  const unit = data.unit === "per_night" ? "per night" : data.unit === "per_day" ? "per day" : data.unit === "per_person" ? "per guest" : data.unit.replace(/_/g, " ");

  return (
    <div className="grid gap-6 lg:layout-calendar lg:screen-fill" data-testid="calendar-pricing">
      <div className="min-w-0">
        <MonthGrid
          data={data}
          selected={selected}
          onPick={pick}
          onDrag={drag}
          onMove={(year, month) => setShown({ year, month })}
        />
        {message && <p className="mt-3 text-sm text-danger">{message}</p>}
      </div>

      <aside className="min-w-0 lg:min-h-0 lg:overflow-y-auto lg:pr-1" data-testid="calendar-panel">
        {panel === "overview" && (
          <>
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-xl font-semibold text-ink">Settings</h2>
              <span className="whitespace-nowrap rounded-pill bg-glass-strong px-3 py-1 text-xs text-ink-2">
                {data.default ? `Prices ${unit}` : "No nightly price"}
              </span>
            </div>
            <p className="mb-4 text-sm text-muted">Choose days on the calendar to set their price or block them.</p>
            <div className="rounded-md border border-glass-line bg-glass px-5 shadow-glass backdrop-blur">
              <Accordion
                {...rowProps("price")}
                title="Price details"
                summary={data.default ? `${money(data.default.amount)} ${unit}` : "No default price yet"}
                testId="price-settings"
              >
                <div className="space-y-4">
                  <DefaultPrice data={data} change={change} unit={unit} />
                  <WeekendPrice data={data} change={change} />
                  <WeeklyPrice weekly={data.weekly} stayPrices={data.stay_prices} base={base} send={saveAndReload} />
                </div>
              </Accordion>
              <Accordion
                {...rowProps("availability")}
                title="Availability settings"
                summary={`${data.stay?.min_days ?? 1}–${data.stay?.max_days ?? 365} night stays`}
                testId="availability-settings-row"
              >
                <div className="space-y-4">
                  <div className="flex flex-wrap gap-3">
                    <DefaultStay data={data} change={change} />
                  </div>
                  <AvailabilitySettings detail={detail} base={base} send={saveAndReload} />
                </div>
              </Accordion>
              <Accordion
                {...rowProps("seasons")}
                title="Seasons"
                summary={data.seasons.length ? `${data.seasons.length} named ${data.seasons.length === 1 ? "season" : "seasons"}` : "No seasons yet"}
                testId="seasons-row"
              >
                <Seasons data={data} base={base} send={saveAndReload} onChanged={() => setVersion((n) => n + 1)} />
              </Accordion>
              <Accordion
                {...rowProps("fees")}
                title="Extra fees"
                summary={`${detail.rules.filter((r) => r.kind === "fee").length} fees`}
                testId="extra-fees-row"
              >
                <ExtraFeesPanel detail={detail} base={base} send={saveAndReload} />
              </Accordion>
            </div>
          </>
        )}

        {(panel === "dates" || panel === "custom" || panel === "cancellation") && start && end && (
          <>
            <div className="mb-4 flex items-center justify-between">
              <span className="rounded-pill bg-accent px-4 py-2 text-sm font-medium text-on-accent" data-testid="selection-pill">
                {rangeText(start, end)}
              </span>
              <button className={buttonClass("secondary")} onClick={clear} aria-label="Clear the selected days">
                ✕
              </button>
            </div>

            {panel === "dates" && (
              <>
                <Card title={allBlocked ? "Blocked" : "Open"}>
                  <p className={`mb-3 text-sm ${allBlocked ? "text-muted" : "text-ink-2"}`}>
                    {allBlocked ? "Guests cannot book these days." : "Guests can book these days."}
                  </p>
                  {allBlocked ? (
                    <button
                      className={buttonClass("primary")}
                      onClick={async () => {
                        for (const block of blocksHere) await change("unblock", { link_id: block.link_id });
                      }}
                    >
                      Open these dates
                    </button>
                  ) : (
                    <button className={buttonClass("primary")} onClick={() => void change("blocked", { start, end })}>
                      Block these dates
                    </button>
                  )}
                </Card>

                <Card title="Price per night">
                  <DatesPrice
                    key={`${start}-${end}-${samePrice ?? ""}`}
                    initial={exactDates?.amount ?? samePrice ?? ""}
                    onSave={(amount) => change("dates_price", { start, end, amount })}
                  />
                  <p className="mt-2 text-xs text-muted">
                    {exactDates ? "A price for exactly these dates." : samePrice ? "Taken from the calendar. Change it to set a price for these dates." : "The days have different prices. Set one price for all of them."}
                  </p>
                </Card>

                <Card title="Season">
                  <SeasonForDates data={data} start={start} end={end} change={change} hasExact={!!exactDates} />
                </Card>

                <button
                  className="mb-4 flex w-full items-center justify-between rounded-md border border-glass-line bg-glass px-5 py-4 text-left shadow-glass"
                  onClick={() => setPanel("custom")}
                >
                  <span>
                    <span className="block font-medium text-ink">Custom settings</span>
                    <span className="block text-sm text-muted">Minimum nights and cancellation</span>
                  </span>
                  <span className="text-xl text-muted">+</span>
                </button>
              </>
            )}

            {panel === "custom" && (
              <Card title="Custom settings for these dates">
                <div className="space-y-4">
                  <div className="flex items-end gap-3">
                    <MinStayForDates
                      key={`min-${start}-${end}-${exactDates?.min_days ?? ""}`}
                      initial={exactDates?.min_days ?? ""}
                      onSave={(value) => change("dates_price", { start, end, min_days: value })}
                    />
                  </div>
                  <button className={`${buttonClass("secondary")} w-full justify-between text-left`} onClick={() => setPanel("cancellation")}>
                    Cancellation policy: {cancellationHere ? cancellationHere.level : "same as the default"} ›
                  </button>
                </div>
                <div className="mt-5 flex justify-end">
                  <button className={buttonClass("primary")} onClick={() => setPanel("dates")}>Done</button>
                </div>
              </Card>
            )}

            {panel === "cancellation" && (
              <Card title="Cancellation policy">
                <CancellationChoice
                  initial={cancellationHere?.level ?? "flexible"}
                  onSave={async (level) => {
                    if (await change("cancellation", { level, start, end })) setPanel("custom");
                  }}
                  onBack={() => setPanel("custom")}
                  existing={cancellationHere?.link_id ?? null}
                  onRemove={async (linkId) => {
                    if (await change("remove_cancellation", { link_id: linkId })) setPanel("custom");
                  }}
                />
                <p className="mt-3 text-xs text-muted">
                  Policies for certain dates stay in this tool and show on the calendar. They are left out of the export
                  until Tony confirms the importer can carry them.
                </p>
              </Card>
            )}
          </>
        )}
      </aside>
    </div>
  );
}

function DefaultPrice(props: { data: CalendarMonthData; change: (what: string, values: Record<string, unknown>) => Promise<boolean>; unit: string }) {
  const { data, change, unit } = props;
  return (
    <label className="block text-sm text-ink-2">
      <span className="mb-1 block">Default price in dollars ({unit})</span>
      <input
        className={INPUT_CLASS}
        defaultValue={data.default?.amount ?? ""}
        key={`default-${data.default?.amount ?? ""}`}
        onBlur={(e) => {
          if (e.target.value !== (data.default?.amount ?? "")) void change("default_price", { amount: e.target.value });
        }}
      />
      <span className="mt-1 block text-xs text-muted">Used for any day that no other price covers.</span>
    </label>
  );
}

function WeekendPrice(props: { data: CalendarMonthData; change: (what: string, values: Record<string, unknown>) => Promise<boolean> }) {
  const { data, change } = props;
  const dayNames = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"];
  const [days, setDays] = useState<string[]>(data.weekend?.days ? data.weekend.days.split(",") : ["friday", "saturday"]);
  const [amount, setAmount] = useState(data.weekend?.amount ?? "");
  return (
    <div className="space-y-2">
      <label className="block text-sm text-ink-2">
        <span className="mb-1 block">Weekend price in dollars</span>
        <input className={INPUT_CLASS} value={amount} onChange={(e) => setAmount(e.target.value)} placeholder="400" />
      </label>
      <div className="flex flex-wrap gap-2 text-xs">
        {dayNames.map((d) => (
          <label key={d} className="flex items-center gap-1 rounded-pill bg-glass-strong px-2 py-1 capitalize">
            <input
              type="checkbox"
              checked={days.includes(d)}
              onChange={(e) => setDays((cur) => (e.target.checked ? [...cur, d] : cur.filter((x) => x !== d)))}
            />
            {d.slice(0, 3)}
          </label>
        ))}
      </div>
      <button className={buttonClass("primary")} onClick={() => void change("weekend_price", { amount, days: days.join(",") })}>
        Save weekend price
      </button>
    </div>
  );
}

// The weekly rates, one row each. A weekly rate is one charge for 7 nights, so it is never shown as a nightly price.
function WeeklyPrice(props: { weekly: PricedRule[]; stayPrices: PricedRule[]; base: string; send: Send }) {
  const { weekly, stayPrices, base, send } = props;
  const [amount, setAmount] = useState("");
  return (
    <div className="space-y-3" data-testid="weekly-rates">
      {weekly.length === 0 && <p className="text-sm text-muted">No weekly rate yet.</p>}
      {weekly.map((rate) => (
        <div key={rate.id} className="rounded-sm bg-glass p-3">
          <TextField
            label={rate.name}
            value={rate.amount ?? ""}
            onSave={(value) => void send("PATCH", `${base}/rules/${rate.id}`, { amount: value }, "price")}
          />
          <p className="mt-1 text-sm font-medium text-ink" data-testid="weekly-line">{priceLine(rate.amount, "flat", true)}</p>
        </div>
      ))}
      {stayPrices.length > 0 && (
        <div className="space-y-3 border-t border-glass-line pt-3" data-testid="stay-prices">
          <p className="text-sm font-medium text-ink">Other stay prices</p>
          {stayPrices.map((rate) => (
            <div key={rate.id} className="rounded-sm bg-glass p-3">
              <TextField
                label={rate.name}
                value={rate.amount ?? ""}
                onSave={(value) => void send("PATCH", `${base}/rules/${rate.id}`, { amount: value }, "price")}
              />
              <label className="mt-2 flex items-center gap-2 text-sm text-ink-2">
                <input
                  type="checkbox"
                  role="switch"
                  checked={false}
                  onChange={() => void send("PATCH", `${base}/rules/${rate.id}`, { kind: "fee" }, "price")}
                />
                Count as a fee instead
              </label>
            </div>
          ))}
        </div>
      )}
      <div className="space-y-2 border-t border-glass-line pt-3">
        <label className="block text-sm text-ink-2">
          <span className="mb-1 block">Add a weekly rate, in dollars for 7 nights</span>
          <input className={INPUT_CLASS} value={amount} onChange={(e) => setAmount(e.target.value)} placeholder="8960" />
        </label>
        <button
          className={buttonClass("primary")}
          onClick={async () => {
            if (await send("POST", `${base}/price-rules`, { name: "Weekly price", amount, frequency: "flat", kind: "rate" }, "price")) setAmount("");
          }}
        >
          Add this weekly rate
        </button>
      </div>
    </div>
  );
}

function DefaultStay(props: { data: CalendarMonthData; change: (what: string, values: Record<string, unknown>) => Promise<boolean> }) {
  const { data, change } = props;
  const [min, setMin] = useState(data.default?.min_days?.toString() ?? "");
  const [max, setMax] = useState(data.default?.max_days?.toString() ?? "");
  return (
    <div className="grid w-full grid-cols-2 gap-4">
      <Field label="Minimum nights">
        <input className={`${INPUT_CLASS} h-10 w-full`} value={min} onChange={(e) => setMin(e.target.value)} onBlur={() => void change("default_settings", { min_days: min, max_days: max })} />
      </Field>
      <Field label="Maximum nights">
        <input className={`${INPUT_CLASS} h-10 w-full`} value={max} onChange={(e) => setMax(e.target.value)} onBlur={() => void change("default_settings", { min_days: min, max_days: max })} />
      </Field>
    </div>
  );
}

function Seasons(props: { data: CalendarMonthData; base: string; send: Send; onChanged: () => void }) {
  const { data, base, send, onChanged } = props;
  return (
    <div className="space-y-5">
      {data.seasons.length === 0 && <p className="text-sm text-muted">No seasons yet. Add one below.</p>}
      {data.seasons.map((season) => (
        <SeasonRow key={season.link_id} season={season} base={base} send={send} onChanged={onChanged} />
      ))}
      <AddSeason base={base} send={send} onChanged={onChanged} />
    </div>
  );
}

function SeasonRow(props: { season: PricedRule & { color: number }; base: string; send: Send; onChanged: () => void }) {
  const { season, base, send, onChanged } = props;
  const colour = SEASON_COLOURS[season.color % SEASON_COLOURS.length];
  const save = async (body: Record<string, unknown>) => {
    if (await send("PATCH", `${base}/rules/${season.id}`, body, "price")) onChanged();
  };
  return (
    <div className="flex gap-3 rounded-md border border-glass-line bg-glass p-3">
    <span aria-hidden="true" className={`w-1.5 shrink-0 rounded-pill ${colour}`} />
    <div className="min-w-0 flex-1">
      <div className="grid grid-cols-2 gap-2">
        <TextField label="Season name" value={season.name} onSave={(value) => void save({ name: value })} />
        <TextField label="Fixed price in dollars" value={season.amount ?? ""} onSave={(value) => void save({ amount: value })} />
        <TextField label="First day" value={season.start ?? ""} type="date" onSave={(value) => void save({ season_start: value || null })} />
        <TextField label="Last day" value={season.end ?? ""} type="date" onSave={(value) => void save({ season_end: value || null })} />
        <TextField label="Minimum nights" value={season.min_days?.toString() ?? ""} onSave={(value) => void save({ min_days: value })} />
      </div>
      {!season.start && !season.end && <p className="mt-2 text-sm text-warn">These seasons have no dates yet. Set the first and last day.</p>}
      <button className={`${buttonClass("secondary")} mt-2`} onClick={() => void send("DELETE", `${base}/rule-links/${season.link_id}`, undefined, "price").then(onChanged)}>
        Remove this season
      </button>
    </div>
    </div>
  );
}

function AddSeason(props: { base: string; send: Send; onChanged: () => void }) {
  const { base, send, onChanged } = props;
  const [name, setName] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [amount, setAmount] = useState("");
  const [nights, setNights] = useState("");
  return (
    <div className="rounded-md bg-glass p-3" data-testid="add-season">
      <p className="mb-2 text-sm font-medium text-ink">Add a season</p>
      <div className="grid grid-cols-2 gap-2">
        <Field label="Season name"><input className={`${INPUT_CLASS} h-10 w-full`} value={name} placeholder="Summer" onChange={(e) => setName(e.target.value)} /></Field>
        <Field label="Fixed price in dollars"><input className={`${INPUT_CLASS} h-10 w-full`} value={amount} placeholder="480" onChange={(e) => setAmount(e.target.value)} /></Field>
        <Field label="First day"><input className={`${INPUT_CLASS} h-10 w-full`} type="date" value={from} onChange={(e) => setFrom(e.target.value)} /></Field>
        <Field label="Last day"><input className={`${INPUT_CLASS} h-10 w-full`} type="date" value={to} onChange={(e) => setTo(e.target.value)} /></Field>
        <Field label="Minimum nights"><input className={`${INPUT_CLASS} h-10 w-full`} value={nights} onChange={(e) => setNights(e.target.value)} /></Field>
      </div>
      <button
        className={`${buttonClass("primary")} mt-3`}
        onClick={async () => {
          const ok = await send("POST", `${base}/price-rules`, {
            name: name || "Season",
            amount,
            frequency: "per_night",
            kind: "rate",
            scope: "season",
            season_start: from || null,
            season_end: to || null,
            min_days: nights || null,
          }, "price");
          if (ok) {
            setName("");
            setAmount("");
            setFrom("");
            setTo("");
            setNights("");
            onChanged();
          }
        }}
      >
        Add this season
      </button>
    </div>
  );
}

function SeasonForDates(props: {
  data: CalendarMonthData;
  start: string;
  end: string;
  change: (what: string, values: Record<string, unknown>) => Promise<boolean>;
  hasExact: boolean;
}) {
  const { data, start, end, change, hasExact } = props;
  const [choice, setChoice] = useState(data.seasons[0]?.id?.toString() ?? "");
  if (data.seasons.length === 0) {
    return <p className="text-sm text-muted">No seasons yet. Add one in Seasons under Price details.</p>;
  }
  return (
    <div className="space-y-3">
      <Select value={choice} onChange={(e) => setChoice(e.target.value)} aria-label="Season for these dates">
        {data.seasons.map((s) => (
          <option key={s.id} value={s.id}>
            {s.name} · {money(s.amount)}
          </option>
        ))}
      </Select>
      <div className="flex flex-wrap gap-2">
        <button className={buttonClass("primary")} onClick={() => void change("apply_season", { rule_id: Number(choice), start, end })}>
          Use this season for these dates
        </button>
        {hasExact && (
          <button className={buttonClass("secondary")} onClick={() => void change("remove_season", { start, end })}>
            Remove season from these dates
          </button>
        )}
      </div>
    </div>
  );
}

function DatesPrice(props: { initial: string | number; onSave: (amount: string) => Promise<boolean> }) {
  const [value, setValue] = useState(String(props.initial));
  return (
    <div className="flex items-center gap-2">
      <span className="text-2xl font-semibold">$</span>
      <input
        className="w-full rounded-sm border border-glass-line bg-glass-strong px-3 py-2 text-2xl font-semibold text-ink"
        value={value}
        onChange={(e) => setValue(e.target.value)}
        onBlur={() => {
          if (value !== String(props.initial) && value !== "") void props.onSave(value);
        }}
        aria-label="Price per night for these dates"
      />
    </div>
  );
}

function MinStayForDates(props: { initial: string | number; onSave: (value: string) => Promise<boolean> }) {
  const [value, setValue] = useState(String(props.initial));
  return (
    <Field label="Minimum nights for these dates">
      <input
        className={`${INPUT_CLASS} h-10 w-full`}
        value={value}
        onChange={(e) => setValue(e.target.value)}
        onBlur={() => {
          if (value !== String(props.initial)) void props.onSave(value);
        }}
      />
    </Field>
  );
}

function CancellationChoice(props: {
  initial: string;
  onSave: (level: string) => Promise<void>;
  onBack: () => void;
  existing: number | null;
  onRemove: (linkId: number) => Promise<void>;
}) {
  const [level, setLevel] = useState(props.initial);
  return (
    <div className="space-y-2">
      <p className="mt-2 rounded-sm bg-warn-soft p-3 text-sm text-warn" data-testid="draft-wording-note">
        Draft wording, to be confirmed with Tony. These explanations are help text only. They are not saved and not exported.
      </p>
      {CANCELLATION_OPTIONS.map((option) => (
        <label
          key={option.value}
          className={`block cursor-pointer rounded-md border p-3 ${level === option.value ? "border-ink bg-glass-strong" : "border-glass-line bg-glass"}`}
        >
          <span className="flex items-center gap-3">
            <input type="radio" name="cancellation" value={option.value} checked={level === option.value} onChange={() => setLevel(option.value)} />
            <span className="font-semibold text-ink">{option.label}</span>
          </span>
          <span className="mt-1 block text-sm leading-snug text-ink-2">{option.text}</span>
        </label>
      ))}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <button className={buttonClass("secondary")} onClick={props.onBack}>
          Cancel
        </button>
        <button className={buttonClass("primary")} onClick={() => void props.onSave(level)}>
          Save
        </button>
      </div>
      {props.existing !== null && (
        <button className={buttonClass("secondary")} onClick={() => void props.onRemove(props.existing as number)}>
          Remove the policy for these dates
        </button>
      )}
    </div>
  );
}

import { useRef, useState } from "react";
import { buttonClass, INPUT_CLASS, useAutosave, Select } from "../ui";

// The team's list says what each detail of an amenity may be: a number, yes or no, a list of words,
// or one choice from a fixed list.
export type Spec = Record<string, string | string[]>;

export interface CatalogItem {
  key: string;
  name: string;
  counted: boolean;
  details: Spec;
}

// Details that are not on the team's list. They are kept with the amenity, labelled "not on the list",
// and treated as the team's standard. The back end stores them under this name.
export const CUSTOM_KEY = "not_on_the_list";
export interface CustomDetail {
  name: string;
  value: string;
}

export function customFromDetails(details: Record<string, unknown> | null): CustomDetail[] {
  const raw = details?.[CUSTOM_KEY];
  if (!Array.isArray(raw)) return [];
  return raw.map((row) => ({ name: String((row as CustomDetail).name ?? ""), value: String((row as CustomDetail).value ?? "") }));
}

// The rows that are sent: a row with no name is left out.
export function customToSend(rows: CustomDetail[]): CustomDetail[] {
  return rows.map((row) => ({ name: row.name.trim(), value: row.value.trim() })).filter((row) => row.name !== "");
}

export function CustomDetailRows(props: { rows: CustomDetail[]; onChange: (rows: CustomDetail[]) => void }) {
  const { rows, onChange } = props;
  return (
    <div className="mt-3 rounded-sm border border-dashed border-line p-3">
      <p className="mb-2 text-sm font-medium text-ink-2">Not on the list</p>
      <p className="mb-2 text-xs text-muted">Anything else worth saying about this, for example a view. Give it a feature and a description.</p>
      {rows.map((row, index) => (
        <div key={index} className="mb-2 flex flex-wrap items-end gap-3">
          <label className="block text-sm text-ink-2">
            <span className="mb-1 block">Feature</span>
            <input
              className={INPUT_CLASS}
              placeholder="View"
              aria-label={`Feature ${index + 1}`}
              value={row.name}
              onChange={(e) => onChange(rows.map((r, i) => (i === index ? { ...r, name: e.target.value } : r)))}
            />
          </label>
          <label className="block text-sm text-ink-2">
            <span className="mb-1 block">Description</span>
            <input
              className={INPUT_CLASS}
              placeholder="Ocean view"
              aria-label={`Description ${index + 1}`}
              value={row.value}
              onChange={(e) => onChange(rows.map((r, i) => (i === index ? { ...r, value: e.target.value } : r)))}
            />
          </label>
          <button className={buttonClass("secondary")} onClick={() => onChange(rows.filter((_, i) => i !== index))}>
            Remove
          </button>
        </div>
      ))}
      <button className={buttonClass("secondary")} onClick={() => onChange([...rows, { name: "", value: "" }])}>
        Add another detail
      </button>
    </div>
  );
}

import { plainLabel as label } from "./labels";

// Form values (text) to the shape the back end expects.
export function fieldsToDetails(spec: Spec, values: Record<string, string>): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const name of Object.keys(spec)) {
    const text = (values[name] ?? "").trim();
    if (text === "") continue;
    const rule = spec[name];
    if (rule === "number") {
      const number = Number(text);
      out[name] = Number.isNaN(number) ? text : number;
    } else if (rule === "yes/no") {
      out[name] = text === "yes";
    } else {
      out[name] = text;
    }
  }
  return out;
}

// Saved details (as the back end sends them) to form values.
export function detailsToFields(spec: Spec, details: Record<string, unknown> | null): Record<string, string> {
  const out: Record<string, string> = {};
  for (const name of Object.keys(spec)) {
    const value = details?.[name];
    if (value === undefined || value === null) out[name] = "";
    else if (typeof value === "boolean") out[name] = value ? "yes" : "no";
    else if (Array.isArray(value)) out[name] = value.join(", ");
    else out[name] = String(value);
  }
  return out;
}

export function DetailFields(props: {
  spec: Spec;
  values: Record<string, string>;
  onChange: (name: string, value: string) => void;
}) {
  const { spec, values, onChange } = props;
  const names = Object.keys(spec);
  if (names.length === 0) return <p className="text-sm text-muted">This item has nothing to set.</p>;
  return (
    <div className="flex flex-wrap gap-4">
      {names.map((name) => {
        const rule = spec[name];
        const current = values[name] ?? "";
        if (rule === "number") {
          return (
            <label key={name} className="block text-sm text-ink-2">
              <span className="mb-1 block">{label(name)}</span>
              <input className={INPUT_CLASS} type="number" value={current} onChange={(e) => onChange(name, e.target.value)} />
            </label>
          );
        }
        if (rule === "yes/no" || Array.isArray(rule)) {
          const choices = rule === "yes/no" ? ["yes", "no"] : (rule as string[]);
          return (
            <label key={name} className="block text-sm text-ink-2">
              <span className="mb-1 block">{label(name)}</span>
              <Select value={current} onChange={(e) => onChange(name, e.target.value)}>
                <option value="">(not set)</option>
                {choices.map((choice) => (
                  <option key={choice} value={choice}>
                    {choice}
                  </option>
                ))}
              </Select>
            </label>
          );
        }
        if (rule === "text") {
          return (
            <label key={name} className="block text-sm text-ink-2">
              <span className="mb-1 block">{label(name)}</span>
              <input className={INPUT_CLASS} value={current} onChange={(e) => onChange(name, e.target.value)} />
            </label>
          );
        }
        return (
          <label key={name} className="block text-sm text-ink-2">
            <span className="mb-1 block">{label(name)} (words, separated by commas)</span>
            <input className={INPUT_CLASS} value={current} onChange={(e) => onChange(name, e.target.value)} />
          </label>
        );
      })}
    </div>
  );
}

// A one-line summary of an amenity's details, for the list of amenities on a room.
export function detailsSummary(details: Record<string, unknown> | null): string {
  if (!details) return "";
  return Object.entries(details)
    .flatMap(([name, value]) => {
      if (name === CUSTOM_KEY) return customFromDetails(details).map((row) => `${row.name}: ${row.value} (not on the list)`);
      return [`${name.replace(/_/g, " ")}: ${Array.isArray(value) ? value.join(", ") : String(value)}`];
    })
    .join(" · ");
}

// The same form as "Add an amenity", filled in with the current values. Changes save about a second
// after the last one, and Done saves at once and closes the form.
export function AmenityEditor(props: {
  item: CatalogItem;
  quantity: number | null;
  details: Record<string, unknown> | null;
  onSave: (body: { quantity?: string; details: Record<string, unknown> | null }) => void;
  onDone: () => void;
}) {
  const { item, quantity, details, onSave, onDone } = props;
  const [qty, setQty] = useState(quantity == null ? "" : String(quantity));
  const [fields, setFields] = useState<Record<string, string>>(() => detailsToFields(item.details, details));
  const [custom, setCustom] = useState<CustomDetail[]>(() => customFromDetails(details));
  const latest = useRef({ qty, fields, custom });
  const auto = useAutosave(() => {
    const now = latest.current;
    const values = fieldsToDetails(item.details, now.fields);
    const rows = customToSend(now.custom);
    onSave({
      ...(item.counted ? { quantity: now.qty } : {}),
      details: rows.length > 0 ? { ...values, [CUSTOM_KEY]: rows } : values,
    });
  });
  const changeCustom = (rows: CustomDetail[]) => {
    latest.current = { ...latest.current, custom: rows };
    setCustom(rows);
    auto.schedule();
  };
  const changeQuantity = (value: string) => {
    latest.current = { ...latest.current, qty: value };
    setQty(value);
    auto.schedule();
  };
  const changeDetail = (name: string, value: string) => {
    const fieldsNow = { ...latest.current.fields, [name]: value };
    latest.current = { ...latest.current, fields: fieldsNow };
    setFields(fieldsNow);
    auto.schedule();
  };
  return (
    <div className="mt-2 rounded-sm border border-line bg-glass-strong p-3" onBlur={auto.flush}>
      <p className="mb-2 text-sm font-medium text-ink">Edit {item.name}</p>
      <div className="flex flex-wrap items-end gap-4">
        {item.counted && (
          <label className="block text-sm text-ink-2">
            <span className="mb-1 block">Quantity</span>
            <input className={INPUT_CLASS} inputMode="numeric" value={qty} onChange={(e) => changeQuantity(e.target.value)} />
          </label>
        )}
        <DetailFields spec={item.details} values={fields} onChange={changeDetail} />
      </div>
      <CustomDetailRows rows={custom} onChange={changeCustom} />
      <div className="mt-3">
        <button
          className={buttonClass("secondary")}
          onClick={() => {
            auto.flush();
            onDone();
          }}
        >
          Done
        </button>
      </div>
    </div>
  );
}


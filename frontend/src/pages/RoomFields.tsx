import { useRef, useState } from "react";
import { api } from "../api";
import { buttonClass, INPUT_CLASS, useAutosave } from "../ui";
import { Room, RoomsPlan } from "../types";
import { CustomDetail, CustomDetailRows, DetailFields, Spec, detailsToFields } from "./AmenityFields";

type Send = (method: string, url: string, body?: unknown, what?: string) => Promise<boolean>;

// On a building with no rooms: read the counts in a plain description ("4 bedrooms, 7 bathrooms"),
// show what would be created, and create it only when the user confirms.
export function RoomsFromDescription(props: { base: string; node: Room; send: Send }) {
  const { base, node, send } = props;
  const [text, setText] = useState("");
  const [plan, setPlan] = useState<RoomsPlan | null>(null);
  const [problem, setProblem] = useState("");
  const url = `${base}/rooms/${node.id}/from-description`;
  return (
    <div className="mt-4 rounded-sm bg-glass p-3" data-testid="rooms-from-description">
      <h4 className="mb-2 text-sm font-medium text-ink">Create rooms from the description</h4>
      <p className="mb-2 text-sm text-muted">
        {node.name} has no rooms yet. Write the counts, for example "4 bedrooms, 7 bathrooms".
      </p>
      <div className="flex flex-wrap items-end gap-3">
        <label className="block text-sm text-ink-2">
          <span className="mb-1 block">Description</span>
          <input className={INPUT_CLASS} value={text} onChange={(e) => setText(e.target.value)} />
        </label>
        <button
          className={buttonClass("secondary")}
          onClick={async () => {
            setProblem("");
            setPlan(null);
            try {
              setPlan(await api.send<RoomsPlan>("POST", url, { text, confirm: false }));
            } catch (error) {
              setProblem(error instanceof Error ? error.message : "could not read the description");
            }
          }}
        >
          Read the counts
        </button>
      </div>
      {problem && <p role="alert" className="mt-2 text-sm text-danger">{problem}</p>}
      {plan && (
        <div className="mt-3 rounded-sm border border-line bg-glass-strong p-3">
          <p className="text-sm text-ink">
            This will create {plan.names.length} spaces inside {plan.building}:
          </p>
          <p className="mt-1 text-sm text-muted">{plan.names.join(", ")}</p>
          <button
            className={`${buttonClass("primary")} mt-3`}
            onClick={async () => {
              if (await send("POST", url, { text, confirm: true })) {
                setPlan(null);
                setText("");
              }
            }}
          >
            Create these {plan.names.length} rooms
          </button>
        </div>
      )}
    </div>
  );
}

// The attributes of a space (a pool's length, width and depth, and so on). Each field saves quietly
// a moment after typing. A blank value removes that attribute.
export function SpaceAttributes(props: { base: string; node: Room; send: Send }) {
  const { base, node, send } = props;
  const spec: Spec = node.attribute_spec;
  const specNames = Object.keys(spec);
  const extra = Object.keys(node.attributes).filter((name) => !specNames.includes(name) && name !== "space_type");
  const everyName = [...specNames, ...extra];
  const [fields, setFields] = useState<Record<string, string>>(() => {
    const initial = detailsToFields(spec, node.attributes);
    for (const name of extra) initial[name] = String(node.attributes[name]);
    return initial;
  });
  const [custom, setCustom] = useState<CustomDetail[]>([]);
  const latest = useRef({ fields, custom });
  const auto = useAutosave(() => {
    const values: Record<string, string> = {};
    for (const name of everyName) values[name] = latest.current.fields[name] ?? "";
    for (const row of latest.current.custom) {
      if (row.name.trim() !== "") values[row.name.trim()] = row.value.trim();
    }
    void send("PATCH", `${base}/rooms/${node.id}/attributes`, { values }, `attributes of ${node.name}`);
  });
  const changeField = (name: string, value: string) => {
    const next = { ...latest.current.fields, [name]: value };
    latest.current = { ...latest.current, fields: next };
    setFields(next);
    auto.schedule();
  };
  const changeCustom = (rows: CustomDetail[]) => {
    latest.current = { ...latest.current, custom: rows };
    setCustom(rows);
    auto.schedule();
  };
  const visibleExtra = extra.filter((name) => (fields[name] ?? "") !== "");
  return (
    <div className="mt-3 rounded-sm border border-line p-3" onBlur={auto.flush} data-testid="space-attributes">
      <p className="mb-2 text-sm font-medium text-ink">Details of {node.name}</p>
      <div className="flex flex-wrap gap-4">
        <DetailFields spec={spec} values={fields} onChange={changeField} />
        {visibleExtra.map((name) => (
          <label key={name} className="block text-sm text-ink-2">
            <span className="mb-1 block">{name.replace(/_/g, " ")}</span>
            <input className={INPUT_CLASS} value={fields[name]} onChange={(e) => changeField(name, e.target.value)} />
          </label>
        ))}
      </div>
      {specNames.length === 0 && visibleExtra.length === 0 && (
        <p className="text-sm text-muted">No details yet. Add one below.</p>
      )}
      <CustomDetailRows rows={custom} onChange={changeCustom} />
    </div>
  );
}

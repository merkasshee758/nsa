import { useState } from "react";
import { buttonClass, INPUT_CLASS, SelectField, TextField } from "../ui";
import { ListingDetail, RuleLink } from "../types";
import { PER_OPTIONS, priceLine } from "./labels";

type Send = (method: string, url: string, body?: unknown, what?: string) => Promise<boolean>;

// "week" is not a team frequency: a weekly price is stored as one charge with "week" in its name.
function perValue(rule: RuleLink): string {
  if (rule.weekly) return "week";
  return rule.frequency ?? "per_night";
}

function perChange(value: string, name: string): { frequency: string; name?: string } {
  if (value === "week") return { frequency: "flat", name: /week/i.test(name) ? name : `Weekly ${name}`.trim() };
  return { frequency: value };
}

// "This listing only" or the number of listings that share the same price.
export function sharingLine(count: number): string {
  return count > 1 ? `Shared by ${count} listings in this business` : "This listing only";
}

function FeeRow(props: { rule: RuleLink; base: string; send: Send }) {
  const { rule, base, send } = props;
  return (
    <div className="mb-4 rounded-sm border border-glass-line bg-glass p-4" data-testid="fee-row">
      <div className="flex flex-wrap items-end gap-3">
        <TextField label="Fee name" value={rule.name} onSave={(value) => void send("PATCH", `${base}/rules/${rule.id}`, { name: value }, "price")} />
        <TextField label="Price in dollars" value={rule.amount ?? ""} onSave={(value) => void send("PATCH", `${base}/rules/${rule.id}`, { amount: value }, "price")} />
        <SelectField
          label="Charged"
          value={perValue(rule)}
          options={PER_OPTIONS}
          onChange={(value) => void send("PATCH", `${base}/rules/${rule.id}`, perChange(value, rule.name), "price")}
        />
      </div>
      {rule.kind === "fee" && (
        <div className="mt-3 flex flex-wrap items-center gap-3">
          <span className="rounded-pill bg-warn-soft px-3 py-1 text-xs font-medium text-warn">Counted as a fee</span>
          <label className="flex items-center gap-2 text-sm text-ink-2">
            <input
              type="checkbox"
              role="switch"
              checked={false}
              onChange={() => void send("PATCH", `${base}/rules/${rule.id}`, { kind: "rate" }, "price")}
            />
            This is a stay price, not a fee
          </label>
        </div>
      )}
      <div className="mt-3 flex flex-wrap items-end gap-3">
        <div className="min-w-64 flex-1">
          <TextField label="Charged when" value={rule.description ?? ""} onSave={(value) => void send("PATCH", `${base}/rules/${rule.id}`, { description: value }, "price")} />
        </div>
        <p className="text-sm font-medium text-ink">{priceLine(rule.amount, rule.frequency, !!rule.weekly)}</p>
      </div>
      <p className="mt-2 text-sm text-ink-2">{sharingLine(rule.shared_by)}</p>
      <button className={`${buttonClass("secondary")} mt-2`} onClick={() => void send("DELETE", `${base}/rule-links/${rule.link_id}`, undefined, "price")}>
        Remove from this listing
      </button>
    </div>
  );
}

function AddFee(props: { base: string; send: Send }) {
  const { base, send } = props;
  const [name, setName] = useState("");
  const [amount, setAmount] = useState("");
  const [per, setPer] = useState("per_person");
  const [when, setWhen] = useState("");
  return (
    <div className="mt-4 rounded-sm bg-glass p-4" data-testid="add-fee">
      <p className="mb-3 text-sm font-medium text-ink">Add an extra fee</p>
      <div className="flex flex-wrap items-end gap-3">
        <label className="block text-sm text-ink-2">
          <span className="mb-1 block">Fee name</span>
          <input className={INPUT_CLASS} value={name} placeholder="Extra guest" onChange={(e) => setName(e.target.value)} />
        </label>
        <label className="block text-sm text-ink-2">
          <span className="mb-1 block">Price in dollars</span>
          <input className={INPUT_CLASS} value={amount} placeholder="75" onChange={(e) => setAmount(e.target.value)} />
        </label>
        <SelectField label="Charged" value={per} options={PER_OPTIONS} onChange={setPer} />
        <label className="block text-sm text-ink-2">
          <span className="mb-1 block">Charged when</span>
          <input className={INPUT_CLASS} value={when} placeholder="A guest arrives after 10 PM" onChange={(e) => setWhen(e.target.value)} />
        </label>
      </div>
      <button
        className={`${buttonClass("primary")} mt-3`}
        onClick={async () => {
          const ok = await send("POST", `${base}/price-rules`, {
            name: name || "Extra fee",
            amount,
            frequency: per === "week" ? "flat" : per,
            kind: "fee",
            description: when,
          }, "price");
          if (ok) {
            setName("");
            setAmount("");
            setWhen("");
          }
        }}
      >
        Add this fee
      </button>
    </div>
  );
}

// The extra fees: an extra guest, a late arrival, lost keys. Each one says when it is charged.
export function ExtraFeesPanel(props: { detail: ListingDetail; base: string; send: Send }) {
  const { detail, base, send } = props;
  const fees = detail.rules.filter((r) => r.type === "pricing" && r.kind === "fee");
  return (
    <div data-testid="extra-fees">
      {fees.length === 0 && <p className="mb-3 text-sm text-muted">No extra fees yet.</p>}
      {fees.map((rule) => (
        <FeeRow key={rule.link_id} rule={rule} base={base} send={send} />
      ))}
      <AddFee base={base} send={send} />
    </div>
  );
}

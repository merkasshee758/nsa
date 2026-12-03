import { useState } from "react";
import { buttonClass, INPUT_CLASS, Select } from "../ui";

export const KIND_LABELS: Record<string, string> = {
  cancellation: "Cancellation",
  house_rules: "House rules",
  damage: "Damage",
  access: "Visible to guests",
};

export const CANCELLATION_LEVELS = [
  { value: "flexible", label: "Flexible" },
  { value: "moderate", label: "Moderate" },
  { value: "strict", label: "Strict" },
];

export interface PolicyValues {
  name: string;
  value: string;
  description: string;
}

// The plain answers a person gives for each kind. The name and value the system stores are built from them.
interface Answers {
  level: string;
  text: string;
  amount: string;
  covers: string;
}

const PLACEHOLDER = "placeholder:text-muted";

export function policyFromAnswers(kind: string, a: Answers): PolicyValues | string {
  if (kind === "cancellation") {
    if (!a.level) return "Choose Flexible, Moderate or Strict.";
    return { name: "Cancellation policy", value: a.level, description: a.text.trim() };
  }
  if (kind === "house_rules") {
    if (!a.text.trim()) return "Write the house rules first.";
    return { name: "House rules", value: "", description: a.text.trim() };
  }
  if (kind === "damage") {
    const amount = Number(a.amount.replace(/,/g, ""));
    if (a.amount.trim() === "" || Number.isNaN(amount) || amount < 0) return "Type the deposit as an amount in dollars, for example 500.";
    return { name: "Damage deposit", value: a.amount.replace(/,/g, "").trim(), description: a.covers.trim() };
  }
  return { name: "Public listing", value: "public", description: "Anyone can view and request to book" };
}

// Reads a saved policy back into the plain answers, so Edit can show them.
export function answersFromRule(kind: string, value: string | null, description: string | null): Answers {
  return {
    level: kind === "cancellation" ? (value ?? "") : "",
    text: kind === "house_rules" || kind === "cancellation" ? (description ?? "") : "",
    amount: kind === "damage" ? (value ?? "") : "",
    covers: kind === "damage" ? (description ?? "") : "",
  };
}

export function PolicyQuestions(props: {
  kind: string;
  initial: Answers;
  submitLabel: string;
  onSubmit: (values: PolicyValues) => Promise<boolean>;
  onCancel: () => void;
}) {
  const { kind, initial, submitLabel, onSubmit, onCancel } = props;
  const [answers, setAnswers] = useState<Answers>(initial);
  const [problem, setProblem] = useState("");
  const set = (field: keyof Answers) => (value: string) => setAnswers({ ...answers, [field]: value });

  return (
    <div data-testid="policy-questions" className="mt-3 rounded-sm border border-line bg-glass p-4">
      {kind === "cancellation" && (
        <>
          <label className="block text-sm text-ink-2">
            <span className="mb-1 block">How strict is the cancellation?</span>
            <Select value={answers.level} onChange={(e) => set("level")(e.target.value)}>
              <option value="">(choose one)</option>
              {CANCELLATION_LEVELS.map((level) => (
                <option key={level.value} value={level.value}>
                  {level.label}
                </option>
              ))}
            </Select>
          </label>
          <label className="mt-3 block text-sm text-ink-2">
            <span className="mb-1 block">Describe the policy in your words</span>
            <textarea
              className={`${INPUT_CLASS} ${PLACEHOLDER} w-full`}
              rows={2}
              placeholder="e.g. Full refund if cancelled 30 days before arrival"
              value={answers.text}
              onChange={(e) => set("text")(e.target.value)}
            />
          </label>
        </>
      )}
      {kind === "house_rules" && (
        <label className="block text-sm text-ink-2">
          <span className="mb-1 block">Write the house rules</span>
          <textarea
            className={`${INPUT_CLASS} ${PLACEHOLDER} w-full`}
            rows={3}
            placeholder="e.g. No parties, quiet after 10 PM"
            value={answers.text}
            onChange={(e) => set("text")(e.target.value)}
          />
        </label>
      )}
      {kind === "damage" && (
        <>
          <label className="block text-sm text-ink-2">
            <span className="mb-1 block">Deposit amount in dollars</span>
            <input
              className={`${INPUT_CLASS} ${PLACEHOLDER} w-full`}
              inputMode="decimal"
              placeholder="e.g. 500"
              value={answers.amount}
              onChange={(e) => set("amount")(e.target.value)}
            />
          </label>
          <label className="mt-3 block text-sm text-ink-2">
            <span className="mb-1 block">What it covers</span>
            <textarea
              className={`${INPUT_CLASS} ${PLACEHOLDER} w-full`}
              rows={2}
              placeholder="e.g. Breakages, lost keys, damage to furniture"
              value={answers.covers}
              onChange={(e) => set("covers")(e.target.value)}
            />
          </label>
        </>
      )}
      {kind === "access" && (
        <p className="text-sm text-ink-2">
          No questions needed. This adds the standard “visible to guests” policy: anyone can view the listing and request to book.
        </p>
      )}
      {problem && <p className="mt-2 text-sm text-danger">{problem}</p>}
      <div className="mt-3 flex gap-2">
        <button
          className={buttonClass("primary")}
          onClick={async () => {
            const built = policyFromAnswers(kind, answers);
            if (typeof built === "string") {
              setProblem(built);
              return;
            }
            if (await onSubmit(built)) onCancel();
          }}
        >
          {submitLabel}
        </button>
        <button className={buttonClass("secondary")} onClick={onCancel}>
          Cancel
        </button>
      </div>
    </div>
  );
}

// "Add policy": choose the kind, then answer its questions.
export function AddPolicyForm(props: {
  kinds: string[];
  onSubmit: (kind: string, values: PolicyValues) => Promise<boolean>;
  onCancel: () => void;
}) {
  const [kind, setKind] = useState(props.kinds[0] ?? "cancellation");
  return (
    <div data-testid="policy-form" className="mt-3 rounded-sm border border-line bg-glass p-4">
      <label className="block text-sm text-ink-2">
        <span className="mb-1 block">What sort of policy?</span>
        <Select value={kind} onChange={(e) => setKind(e.target.value)}>
          {props.kinds.map((k) => (
            <option key={k} value={k}>
              {KIND_LABELS[k] ?? k}
            </option>
          ))}
        </Select>
      </label>
      <PolicyQuestions
        key={kind}
        kind={kind}
        initial={{ level: "", text: "", amount: "", covers: "" }}
        submitLabel="Save policy"
        onSubmit={(values) => props.onSubmit(kind, values)}
        onCancel={props.onCancel}
      />
    </div>
  );
}

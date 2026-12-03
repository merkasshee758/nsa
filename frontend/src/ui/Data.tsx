import type { ReactNode, ThHTMLAttributes, TdHTMLAttributes } from "react";
import { GLASS } from "./Surfaces";

export const percent = (score: number | null): string => (score === null ? "–" : `${score}%`);

// Status tones. Each tone is also said in words by the text inside the tag.
export type Tone = "good" | "warn" | "bad" | "info" | "neutral";

const TAG: Record<Tone, string> = {
  good: "bg-success-soft text-success",
  warn: "bg-warn-soft text-warn",
  bad: "bg-danger-soft text-danger",
  info: "bg-accent-soft text-ink",
  neutral: "bg-track text-ink-2",
};

// A small label with a word in it, for a status, a kind or a count.
export function Tag(props: { tone?: Tone; children: ReactNode }) {
  return (
    <span className={`inline-flex items-center whitespace-nowrap rounded-pill px-3 py-1 text-xs font-medium ${TAG[props.tone ?? "neutral"]}`}>
      {props.children}
    </span>
  );
}

// A round meter for a score from 0 to 100, with the number in the middle.
export function ScoreRing(props: { score: number | null; size?: number }) {
  const size = props.size ?? 48;
  const radius = size / 2 - 4;
  const length = 2 * Math.PI * radius;
  const value = props.score ?? 0;
  return (
    <svg
      width={size}
      height={size}
      role="img"
      aria-label={props.score === null ? "No score yet" : `Score ${props.score}%`}
      className="shrink-0"
    >
      <circle cx={size / 2} cy={size / 2} r={radius} fill="none" strokeWidth="4" className="stroke-track" />
      {props.score !== null && (
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          strokeWidth="4"
          strokeLinecap="round"
          className="stroke-accent"
          strokeDasharray={`${(value / 100) * length} ${length}`}
          transform={`rotate(-90 ${size / 2} ${size / 2})`}
        />
      )}
      <text x="50%" y="50%" dominantBaseline="central" textAnchor="middle" className="fill-ink text-xs font-semibold">
        {props.score === null ? "–" : props.score}
      </text>
    </svg>
  );
}

// A bar that fills from 0 to 100. The label says the number, so colour is not the only cue.
export function ProgressBar(props: { value: number; label: string }) {
  const value = Math.max(0, Math.min(100, Math.round(props.value)));
  return (
    <div>
      <div className="mb-1 flex justify-between text-xs text-ink-2">
        <span>{props.label}</span>
        <span className="tabular-nums">{value}%</span>
      </div>
      <div
        role="progressbar"
        aria-label={props.label}
        aria-valuenow={value}
        aria-valuemin={0}
        aria-valuemax={100}
        className="h-2 overflow-hidden rounded-pill bg-track"
      >
        <div className="h-full rounded-pill bg-accent" style={{ width: `${value}%` }} />
      </div>
    </div>
  );
}

// A table on a glass card. Its header and cells use the Th and Td parts below.
export function Table(props: { label: string; children: ReactNode; testId?: string }) {
  return (
    <div className={`overflow-x-auto ${GLASS}`} data-testid={props.testId}>
      <table aria-label={props.label} className="w-full border-collapse text-left text-sm">
        {props.children}
      </table>
    </div>
  );
}

export function Th(props: ThHTMLAttributes<HTMLTableCellElement> & { numeric?: boolean }) {
  const { numeric, className = "", ...rest } = props;
  return (
    <th
      {...rest}
      scope={rest.scope ?? "col"}
      className={`border-b border-line bg-glass-strong p-3 text-xs font-medium uppercase tracking-wide text-ink-2 ${numeric ? "text-right" : ""} ${className}`}
    />
  );
}

export function Td(props: TdHTMLAttributes<HTMLTableCellElement> & { numeric?: boolean }) {
  const { numeric, className = "", ...rest } = props;
  return (
    <td
      {...rest}
      className={`border-b border-line p-3 align-middle text-ink ${numeric ? "text-right tabular-nums" : ""} truncate ${className}`}
    />
  );
}

// One record in a list: its name, its status word, one to three key facts, and one action.
export function RecordRow(props: {
  name: string;
  status?: { label: string; tone: Tone };
  facts?: string[];
  action?: ReactNode;
  testId?: string;
}) {
  return (
    <li
      data-testid={props.testId}
      className={`flex flex-wrap items-center justify-between gap-3 p-4 ${GLASS}`}
    >
      <div className="min-w-0">
        <p className="flex flex-wrap items-center gap-2 font-semibold text-ink">
          <span className="truncate" title={props.name}>{props.name}</span>
          {props.status && <Tag tone={props.status.tone}>{props.status.label}</Tag>}
        </p>
        {props.facts && props.facts.length > 0 && (
          <p className="mt-1 text-sm text-muted">{props.facts.join(" · ")}</p>
        )}
      </div>
      {props.action && <div className="shrink-0">{props.action}</div>}
    </li>
  );
}

// One day on the calendar. Selected and range days are solid or soft accent, never colour alone:
// each has a label that a screen reader reads.
export function DayCell(props: {
  day: number;
  label: string;
  price?: string;
  season?: string;
  today?: boolean;
  outside?: boolean;
  selected?: boolean;
  inRange?: boolean;
  onClick?: () => void;
}) {
  const state = props.selected
    ? "bg-accent text-on-accent"
    : props.inRange
      ? "bg-accent-soft text-ink"
      : props.outside
        ? "text-muted"
        : "bg-glass-strong text-ink hover:bg-glass";
  return (
    <button
      type="button"
      aria-label={props.label}
      aria-pressed={props.selected ? true : undefined}
      onClick={props.onClick}
      className={`flex h-16 flex-col items-start justify-between rounded-md border border-line p-2 text-left text-sm ${state} ${
        props.today ? "font-bold underline underline-offset-4" : ""
      }`}
    >
      <span className="tabular-nums">{props.day}</span>
      {props.price && <span className="max-w-full truncate text-xs tabular-nums">{props.price}</span>}
      {props.season && <span className="max-w-full truncate text-xs text-ink-2">{props.season}</span>}
    </button>
  );
}

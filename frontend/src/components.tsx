import { createContext, useCallback, useContext, useEffect, useId, useRef, useState, type ReactNode } from "react";

// Waits about a second after the last change, then saves. Leaving a box or pressing Save saves at once.
export const SAVE_DELAY_MS = 1000;

// The listing page provides this, so every field can say it has changes not yet sent.
// track(id, flush) registers a pending change; track(id, null) clears it.
export type Track = (id: string, flush: (() => void) | null) => void;
export const SaveContext = createContext<Track>(() => undefined);

export function useAutosave(save: () => void) {
  const track = useContext(SaveContext);
  const id = useId();
  const saveRef = useRef(save);
  saveRef.current = save;
  const timer = useRef<number | undefined>(undefined);
  const dirty = useRef(false);

  const flush = useCallback(() => {
    window.clearTimeout(timer.current);
    timer.current = undefined;
    if (!dirty.current) return;
    dirty.current = false;
    track(id, null);
    saveRef.current();
  }, [track, id]);

  const schedule = useCallback(() => {
    dirty.current = true;
    track(id, flush);
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(flush, SAVE_DELAY_MS);
  }, [track, id, flush]);

  useEffect(() => () => flush(), [flush]);
  return { schedule, flush, dirty };
}

function useDraft(value: string, onSave: (text: string) => void) {
  const [draft, setDraft] = useState(value);
  const draftRef = useRef(draft);
  draftRef.current = draft;
  const valueRef = useRef(value);
  valueRef.current = value;
  const onSaveRef = useRef(onSave);
  onSaveRef.current = onSave;
  const auto = useAutosave(() => {
    if (draftRef.current !== valueRef.current) onSaveRef.current(draftRef.current);
  });
  // Show the saved value again, unless the user is still typing.
  useEffect(() => {
    if (!auto.dirty.current) setDraft(value);
  }, [value, auto.dirty]);
  const change = (text: string) => {
    setDraft(text);
    auto.schedule();
  };
  return { draft, change, onBlur: auto.flush };
}

export const INPUT = "rounded-md border border-slate-300 px-3 py-1.5 text-sm text-slate-900";
export const BUTTON = "rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-stone-300 disabled:text-stone-700";
export const BUTTON_QUIET =
  "rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50 disabled:cursor-not-allowed disabled:text-slate-600 disabled:opacity-70";

export function TextField(props: {
  label: string;
  value: string;
  onSave: (value: string) => void;
  type?: string;
  placeholder?: string;
}) {
  const { label, value, onSave, type = "text", placeholder } = props;
  const { draft, change, onBlur } = useDraft(value, onSave);
  return (
    <label className="block text-sm text-slate-700">
      <span className="mb-1 block">{label}</span>
      <input
        className={`${INPUT} w-full`}
        type={type}
        placeholder={placeholder}
        value={draft}
        onChange={(event) => change(event.target.value)}
        onBlur={onBlur}
      />
    </label>
  );
}

export function LongTextField(props: { label: string; value: string; onSave: (value: string) => void }) {
  const { label, value, onSave } = props;
  const { draft, change, onBlur } = useDraft(value, onSave);
  return (
    <label className="block text-sm text-slate-700">
      <span className="mb-1 block">{label}</span>
      <textarea
        className={`${INPUT} w-full`}
        rows={3}
        value={draft}
        onChange={(event) => change(event.target.value)}
        onBlur={onBlur}
      />
    </label>
  );
}

export function SelectField(props: {
  label: string;
  value: string;
  options: { value: string; label: string }[];
  onChange: (value: string) => void;
}) {
  const { label, value, options, onChange } = props;
  return (
    <label className="block text-sm text-slate-700">
      <span className="mb-1 block">{label}</span>
      <select className={INPUT} value={value} onChange={(event) => onChange(event.target.value)}>
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
    </label>
  );
}

// The soft, frosted look shared by the dashboard and every page.
export const FROST = "rounded-2xl border border-white/70 bg-white/70 shadow-sm backdrop-blur";

export function Card(props: { title: string; hint: string; children: ReactNode }) {
  return (
    <section className={`mb-6 p-6 ${FROST}`}>
      <h3 className="text-lg font-semibold text-slate-900">{props.title}</h3>
      <p className="mb-4 text-sm text-slate-500">{props.hint}</p>
      {props.children}
    </section>
  );
}

export function percent(score: number | null): string {
  return score === null ? "–" : `${score}%`;
}

export function when(iso: string): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? iso : date.toLocaleString();
}

// A page title. With an image, the title sits over a soft photo.
export function PageHeader(props: { title: string; text: string; image?: string; children?: ReactNode }) {
  if (props.image) {
    return (
      <header className="mb-6">
        <div className="relative h-52 overflow-hidden rounded-3xl shadow-sm">
          <img src={props.image} alt="" className="h-full w-full object-cover" />
          <div className="absolute inset-0 bg-gradient-to-r from-slate-900/70 via-slate-900/30 to-transparent" />
          <div className="absolute inset-x-0 bottom-0 p-6 text-white">
            <h2 className="text-3xl font-bold">{props.title}</h2>
            <p className="mt-1 text-sm text-white/90">{props.text}</p>
          </div>
        </div>
        {props.children}
      </header>
    );
  }
  return (
    <header className="mb-6">
      <h2 className="text-3xl font-bold text-slate-900">{props.title}</h2>
      <p className="mt-1 text-slate-600">{props.text}</p>
      {props.children}
    </header>
  );
}

// A small round score meter, for a business or listing.
export function ScoreRing(props: { score: number | null; size?: number }) {
  const size = props.size ?? 48;
  const radius = size / 2 - 4;
  const length = 2 * Math.PI * radius;
  const value = props.score ?? 0;
  return (
    <svg width={size} height={size} role="img" aria-label={props.score === null ? "No score yet" : `Score ${props.score}%`} className="shrink-0">
      <circle cx={size / 2} cy={size / 2} r={radius} fill="none" stroke="#e2e8f0" strokeWidth="4" />
      <circle
        cx={size / 2}
        cy={size / 2}
        r={radius}
        fill="none"
        stroke="#6366f1"
        strokeWidth="4"
        strokeLinecap="round"
        strokeDasharray={`${(value / 100) * length} ${length}`}
        transform={`rotate(-90 ${size / 2} ${size / 2})`}
      />
      <text x="50%" y="50%" dominantBaseline="central" textAnchor="middle" fontSize="11" fill="#334155">
        {props.score === null ? "–" : props.score}
      </text>
    </svg>
  );
}

const TAG_TONES = {
  amber: "bg-amber-100 text-amber-900",
  green: "bg-emerald-100 text-emerald-900",
  sky: "bg-sky-100 text-sky-900",
  violet: "bg-violet-100 text-violet-900",
  rose: "bg-rose-100 text-rose-900",
  slate: "bg-slate-200 text-slate-800",
} as const;
export type Tone = keyof typeof TAG_TONES;

// A small coloured label.
export function Tag(props: { tone: Tone; children: ReactNode }) {
  return <span className={`inline-block rounded-full px-2.5 py-0.5 text-xs font-medium ${TAG_TONES[props.tone]}`}>{props.children}</span>;
}

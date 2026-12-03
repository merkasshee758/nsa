import { createContext, useCallback, useContext, useEffect, useId, useRef, useState, type ReactNode, type SelectHTMLAttributes } from "react";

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

// The look of every text box, select and text area. 40 px high, labels sit above them.
export const INPUT_CLASS =
  "rounded-sm border border-line bg-glass-strong px-3 py-2 text-sm text-ink placeholder:text-muted disabled:opacity-60";

// A label above a control. The label is always visible; placeholders are only examples.
export function Field(props: { label: string; hint?: string; children: ReactNode; error?: string }) {
  return (
    <label className="block text-sm text-ink-2">
      <span className="mb-1 block font-medium text-ink">{props.label}</span>
      {props.children}
      {props.hint && !props.error && <span className="mt-1 block text-xs text-muted">{props.hint}</span>}
      {props.error && (
        <span role="alert" className="mt-1 block text-xs text-danger">
          {props.error}
        </span>
      )}
    </label>
  );
}

// A text box that saves as you type, and at once when you leave it.
export function TextField(props: {
  label: string;
  value: string;
  onSave: (value: string) => void;
  type?: string;
  placeholder?: string;
  hint?: string;
}) {
  const { label, value, onSave, type = "text", placeholder, hint } = props;
  const { draft, change, onBlur } = useDraft(value, onSave);
  return (
    <Field label={label} hint={hint}>
      <input
        className={`${INPUT_CLASS} h-10 w-full`}
        type={type}
        placeholder={placeholder}
        value={draft}
        onChange={(event) => change(event.target.value)}
        onBlur={onBlur}
      />
    </Field>
  );
}

export function LongTextField(props: { label: string; value: string; onSave: (value: string) => void }) {
  const { label, value, onSave } = props;
  const { draft, change, onBlur } = useDraft(value, onSave);
  return (
    <Field label={label}>
      <textarea
        className={`${INPUT_CLASS} w-full`}
        rows={3}
        value={draft}
        onChange={(event) => change(event.target.value)}
        onBlur={onBlur}
      />
    </Field>
  );
}

// A native select with the same box as a text field. The arrow sits 12 px in from the right edge,
// and the text stops 32 px in, so neither touches the border.
export function Select(props: SelectHTMLAttributes<HTMLSelectElement> & { children: ReactNode }) {
  const { className = "", children, ...rest } = props;
  return (
    <span className="relative block w-full">
      <select {...rest} className={`${INPUT_CLASS} h-10 w-full appearance-none pr-8 ${className}`}>
        {children}
      </select>
      <svg
        aria-hidden="true"
        viewBox="0 0 24 24"
        className="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 fill-none stroke-ink-2 stroke-2"
      >
        <path d="M6 9l6 6 6-6" />
      </svg>
    </span>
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
    <Field label={label}>
      <Select value={value} onChange={(event) => onChange(event.target.value)}>
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </Select>
    </Field>
  );
}

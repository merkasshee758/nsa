import type { ButtonHTMLAttributes, ReactNode } from "react";

// Four kinds of button. Pick one per action: one primary per screen, the rest secondary or quiet.
export type ButtonKind = "primary" | "secondary" | "quiet" | "danger";

const KIND: Record<ButtonKind, string> = {
  primary: "bg-accent text-on-accent hover:bg-accent-hover",
  secondary: "border border-line bg-glass-strong text-ink hover:bg-glass",
  quiet: "text-ink-2 underline-offset-4 hover:text-ink hover:underline",
  danger: "bg-danger text-on-accent hover:opacity-90",
};

// The class names for a button, for links and selects that cannot be a <button>.
export function buttonClass(kind: ButtonKind = "secondary"): string {
  return [
    "inline-flex h-10 items-center justify-center gap-2 rounded-sm px-4 text-sm font-medium",
    "transition-colors duration-150 disabled:cursor-not-allowed disabled:opacity-60",
    KIND[kind],
  ].join(" ");
}

// Busy keeps the label and the focus: it sets aria-disabled and ignores clicks, so the button is not
// removed from the keyboard order. A spinner and a short present-tense label say what is happening.
export function Button(
  props: ButtonHTMLAttributes<HTMLButtonElement> & { kind?: ButtonKind; busy?: boolean; busyLabel?: string; children: ReactNode },
) {
  const { kind = "secondary", busy = false, busyLabel, children, onClick, className = "", disabled, ...rest } = props;
  return (
    <button
      {...rest}
      type={rest.type ?? "button"}
      disabled={disabled}
      aria-disabled={busy || undefined}
      aria-busy={busy || undefined}
      onClick={(event) => {
        if (busy) return;
        onClick?.(event);
      }}
      className={`${buttonClass(kind)} ${className}`}
    >
      {busy && <span aria-hidden="true" className="h-3 w-3 animate-spin rounded-pill border-2 border-current border-r-transparent" />}
      {busy && busyLabel ? busyLabel : children}
    </button>
  );
}

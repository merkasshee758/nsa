import type { ReactNode } from "react";

// The glass surface every card, panel and table sits on.
export const GLASS = "rounded-md border border-glass-line bg-glass shadow-glass backdrop-blur";

// A group of related content. Use one card per group, never cards inside cards.
export function Card(props: { title?: string; hint?: string; children: ReactNode; className?: string; testId?: string }) {
  return (
    <section className={`mb-6 p-6 ${GLASS} ${props.className ?? ""}`} data-testid={props.testId}>
      {props.title && <h3 className="text-lg font-semibold text-ink">{props.title}</h3>}
      {props.hint && <p className="mb-4 text-sm text-muted">{props.hint}</p>}
      {props.children}
    </section>
  );
}

// The page title says where the user is. Optional text under it, and optional buttons on the right.
export function PageHeader(props: { title: string; text?: string; actions?: ReactNode; children?: ReactNode }) {
  return (
    <header className="page-header-band mb-6 flex flex-wrap items-start justify-between gap-4">
      <div className="min-w-0">
        <h2 className="text-2xl font-bold tracking-tight text-ink">{props.title}</h2>
        {props.text && <p className="mt-1 max-w-3xl text-sm text-ink-2">{props.text}</p>}
        {props.children}
      </div>
      {props.actions && <div className="flex flex-wrap items-center gap-2">{props.actions}</div>}
    </header>
  );
}

// A panel that slides in beside the work. It has a title, a close button and a body.
export function SidePanel(props: { title: string; onClose: () => void; children: ReactNode; testId?: string }) {
  return (
    <aside
      role="complementary"
      aria-label={props.title}
      data-testid={props.testId}
      className={`w-panel shrink-0 rounded-lg border border-glass-line bg-glass-strong p-6 shadow-raised backdrop-blur`}
    >
      <div className="mb-4 flex items-start justify-between gap-3">
        <h3 className="text-lg font-semibold text-ink">{props.title}</h3>
        <button
          type="button"
          onClick={props.onClose}
          className="h-10 rounded-sm px-4 text-sm text-ink-2 hover:bg-glass hover:text-ink"
        >
          Close
        </button>
      </div>
      {props.children}
    </aside>
  );
}

// A number with its label, period and change. The change has a word and an arrow, not only colour.
export function StatCard(props: { label: string; value: string; period?: string; change?: string; changeTone?: "good" | "bad" | "neutral" }) {
  const tone = props.changeTone === "good" ? "text-success" : props.changeTone === "bad" ? "text-danger" : "text-muted";
  return (
    <div className={`p-5 ${GLASS}`}>
      <p className="text-sm text-ink-2">{props.label}</p>
      <p className="mt-1 text-2xl font-bold tabular-nums text-ink">{props.value}</p>
      {props.period && <p className="mt-1 text-xs text-muted">{props.period}</p>}
      {props.change && <p className={`mt-2 text-xs font-medium ${tone}`}>{props.change}</p>}
    </div>
  );
}

// What is here, why it is empty, and the first thing to do. Never a blank panel.
export function EmptyState(props: { title: string; text: string; action?: ReactNode }) {
  return (
    <div className={`p-6 text-center ${GLASS}`} role="status">
      <p className="font-semibold text-ink">{props.title}</p>
      <p className="mx-auto mt-1 max-w-md text-sm text-ink-2">{props.text}</p>
      {props.action && <div className="mt-4 flex justify-center">{props.action}</div>}
    </div>
  );
}

const SKELETON_WIDTHS = ["w-full", "w-11/12", "w-10/12", "w-9/12"];

// Grey blocks the shape of the content, shown while data loads. It is read by screen readers as one status.
export function LoadingSkeleton(props: { rows?: number; label?: string }) {
  const rows = props.rows ?? 4;
  return (
    <div role="status" aria-label={props.label ?? "Loading"} className={`p-6 ${GLASS}`}>
      <p className="sr-only">{props.label ?? "Loading"}</p>
      <div className="space-y-3" aria-hidden="true">
        {Array.from({ length: rows }, (_, i) => (
          <div key={i} className={`h-10 animate-pulse rounded-sm bg-skeleton ${SKELETON_WIDTHS[i % SKELETON_WIDTHS.length]}`} />
        ))}
      </div>
    </div>
  );
}

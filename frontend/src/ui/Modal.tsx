import { useEffect, useId, useRef, type ReactNode } from "react";
import { buttonClass } from "./Button";

// A pop-up window for long content. It has its own scroll and never pushes the page down.
// Closes with its Close button, the Escape key, or a click on the dimmed area outside it.
export function Modal(props: { open: boolean; title: string; onClose: () => void; children: ReactNode; testId?: string }) {
  const { open, title, onClose, children, testId } = props;
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);

  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      data-testid={testId}
      onClose={onClose}
      onClick={(event) => {
        if (event.target === ref.current) onClose();
      }}
      className="modal-box m-auto overflow-hidden rounded-lg border border-glass-line bg-surface p-0 text-ink shadow-raised backdrop:bg-ink/40"
    >
      <div className="flex max-h-full flex-col">
        <div className="flex shrink-0 items-center justify-between gap-4 border-b border-line px-6 py-4">
          <h2 id={titleId} className="text-lg font-semibold text-ink">
            {title}
          </h2>
          <button type="button" className={buttonClass("secondary")} onClick={onClose}>
            Close
          </button>
        </div>
        <div className="min-h-0 overflow-y-auto px-6 py-5">{children}</div>
      </div>
    </dialog>
  );
}

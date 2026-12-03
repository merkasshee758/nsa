import { useEffect, useRef } from "react";

// Warns before leaving a page that has changes not yet saved. Every page that can have such changes registers
// here. The Back button and the links call confirmLeave() before they move, so the question is asked once.
export const LEAVE_MESSAGE = "You have changes that are not saved. Leave this page without saving them?";

const dirtyChecks = new Set<() => boolean>();
let skipNextHashChange = false;

// True when it is fine to leave: nothing is unsaved, or the user says leave anyway.
export function confirmLeave(): boolean {
  const unsaved = [...dirtyChecks].some((isDirty) => isDirty());
  if (!unsaved) return true;
  if (!window.confirm(LEAVE_MESSAGE)) return false;
  skipNextHashChange = true; // the move that follows is the one just confirmed
  return true;
}

export function useLeaveGuard(dirty: boolean): void {
  const dirtyRef = useRef(dirty);
  dirtyRef.current = dirty;

  useEffect(() => {
    const isDirty = () => dirtyRef.current;
    dirtyChecks.add(isDirty);

    const onBeforeUnload = (event: BeforeUnloadEvent) => {
      if (!isDirty()) return;
      event.preventDefault();
      event.returnValue = "";
    };

    // Links inside the app: stop the move before the address changes.
    const onClick = (event: MouseEvent) => {
      const link = (event.target as Element | null)?.closest?.("a[href]");
      if (!link || !isDirty()) return;
      const href = link.getAttribute("href") ?? "";
      if (!href.startsWith("#") || href === window.location.hash) return;
      if (!confirmLeave()) {
        event.preventDefault();
        event.stopPropagation();
      }
    };

    // The browser's own Back and Forward buttons: the address has changed already, so put it back if the user says stay.
    let last = window.location.hash;
    let undoing = false;
    const onHashChange = () => {
      if (undoing) {
        undoing = false;
        return;
      }
      if (skipNextHashChange) {
        skipNextHashChange = false;
        last = window.location.hash;
        return;
      }
      if (isDirty() && !confirmLeave()) {
        if (window.location.hash !== last) {
          undoing = true;
          window.location.hash = last;
        }
        return;
      }
      last = window.location.hash;
    };

    window.addEventListener("beforeunload", onBeforeUnload);
    document.addEventListener("click", onClick, true);
    window.addEventListener("hashchange", onHashChange);
    return () => {
      dirtyChecks.delete(isDirty);
      window.removeEventListener("beforeunload", onBeforeUnload);
      document.removeEventListener("click", onClick, true);
      window.removeEventListener("hashchange", onHashChange);
    };
  }, []);
}

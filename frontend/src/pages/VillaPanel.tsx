import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "../api";
import { Button, Card } from "../ui";

interface Suggestion {
  count: number;
  names: string[];
  listings: { id: number; name: string }[];
}

// Stay listings whose name says Villa are offered as villas. Nothing changes until the owner presses a button.
// Every change is logged and can be undone from here.
export function VillaPanel(props: { workspaceId: number; onChanged: () => void }) {
  const { workspaceId, onChanged } = props;
  const [suggestion, setSuggestion] = useState<Suggestion | null>(null);
  const [reviewing, setReviewing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [actionId, setActionId] = useState<number | null>(null);
  const [message, setMessage] = useState("");

  const load = useCallback(async () => {
    setSuggestion(await api.get<Suggestion>(`/api/workspaces/${workspaceId}/villa-suggestion`));
  }, [workspaceId]);

  useEffect(() => {
    void load();
  }, [load]);

  // Marks the listings in the list, or only the one given. One bulk action, so one undo covers it.
  const mark = async (listingIds?: number[]) => {
    setBusy(true);
    try {
      const body: Record<string, unknown> = { confirm: true };
      if (listingIds) body.listing_ids = listingIds;
      const done = await api.send<{ action_id: number | null; listings: number }>(
        "POST",
        `/api/workspaces/${workspaceId}/mark-villas`,
        body,
      );
      setActionId(done.action_id);
      setMessage(
        `Marked ${done.listings} ${done.listings === 1 ? "listing" : "listings"} as ${done.listings === 1 ? "a villa" : "villas"}.`,
      );
      onChanged();
      await load();
    } catch (problem) {
      setMessage(problem instanceof ApiError || problem instanceof Error ? problem.message : "Not marked");
    } finally {
      setBusy(false);
    }
  };

  const undo = async () => {
    if (actionId === null) return;
    try {
      await api.send("POST", `/api/bulk-actions/${actionId}/undo`);
      setActionId(null);
      onChanged();
      await load();
      setMessage("Undone: those listings are no longer marked as villas.");
    } catch (problem) {
      setMessage(problem instanceof Error ? problem.message : "Not undone");
    }
  };

  if (!suggestion || suggestion.count === 0) {
    return actionId !== null ? <UndoLine message={message} onUndo={() => void undo()} /> : null;
  }

  const count = suggestion.count;
  return (
    <Card testId="villa-panel">
      <p className="text-sm text-ink">
        {count === 1
          ? "1 of these stays looks like a villa (its name has 'Villa' in it). Mark it as a villa?"
          : `${count} of these stays look like villas (their name has 'Villa' in it). Mark them as villas?`}
      </p>
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <Button kind="primary" busy={busy} busyLabel="Marking…" onClick={() => void mark()}>
          {count === 1 ? "Mark as a villa" : "Mark all as villas"}
        </Button>
        {count > 1 && (
          <Button kind="secondary" aria-expanded={reviewing} onClick={() => setReviewing(!reviewing)}>
            Review one by one
          </Button>
        )}
        {actionId !== null && (
          <>
            <span role="status" className="text-sm text-ink-2">{message}</span>
            <Button kind="quiet" onClick={() => void undo()}>
              Undo
            </Button>
          </>
        )}
      </div>
      {actionId === null && message && <p role="status" className="mt-3 text-sm text-ink-2">{message}</p>}
      {reviewing && (
        <ul className="mt-4 space-y-2" aria-label="Stays to review">
          {suggestion.listings.map((listing) => (
            <li key={listing.id} className="flex flex-wrap items-center justify-between gap-3 rounded-sm border border-line bg-glass-strong p-3">
              <span className="text-sm font-medium text-ink">{listing.name}</span>
              <Button kind="secondary" disabled={busy} onClick={() => void mark([listing.id])}>
                Mark as a villa
              </Button>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

// After the list is empty, the undo stays on screen until it is used.
function UndoLine(props: { message: string; onUndo: () => void }) {
  return (
    <Card testId="villa-panel">
      <div className="flex flex-wrap items-center gap-3">
        <span role="status" className="text-sm text-ink-2">{props.message}</span>
        <Button kind="quiet" onClick={props.onUndo}>
          Undo
        </Button>
      </div>
    </Card>
  );
}

import { useEffect, useState } from "react";
import { api } from "../api";
import { buttonClass, GLASS, PageHeader } from "../ui";

interface Suggestion {
  rule_id: number;
  listing_id: number;
  listing_name: string;
  rule_name: string;
  start: string;
  end: string;
}

// Season dates read from rate names, one row each. Nothing is saved until Use is pressed.
// Ignore hides a row here only. Every saved batch can be undone with the button shown after it.
export function SeasonReview(props: { workspaceId: number }) {
  const { workspaceId } = props;
  const [items, setItems] = useState<Suggestion[] | null>(null);
  const [ignored, setIgnored] = useState<number[]>([]);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [undoId, setUndoId] = useState<number | null>(null);

  const load = () =>
    api
      .get<{ items: Suggestion[] }>(`/api/workspaces/${workspaceId}/season-suggestions`)
      .then((page) => setItems(page.items))
      .catch((problem: Error) => setError(problem.message));

  useEffect(() => {
    void load();
  }, [workspaceId]);

  const accept = async (rows: Suggestion[]) => {
    if (rows.length === 0) return;
    setError("");
    try {
      const result = await api.send<{ action_id: number | null; rules: number; listings: number; skipped: string[] }>(
        "POST",
        `/api/workspaces/${workspaceId}/season-suggestions/accept`,
        { rule_ids: rows.map((r) => r.rule_id) },
      );
      setUndoId(result.action_id);
      setMessage(
        result.action_id === null
          ? "Nothing was saved: those rates already have dates."
          : `Saved season dates for ${result.rules} rate${result.rules === 1 ? "" : "s"} on ${result.listings} listing${result.listings === 1 ? "" : "s"}.`,
      );
      await load();
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : "Not saved");
    }
  };

  const undo = async () => {
    if (undoId === null) return;
    try {
      await api.send("POST", `/api/bulk-actions/${undoId}/undo`);
      setUndoId(null);
      setMessage("Undone. The season dates from that batch are cleared.");
      await load();
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : "Not undone");
    }
  };

  if (items === null) return <p className="text-sm text-muted">{error || "Reading the rate names…"}</p>;

  const shown = items.filter((i) => !ignored.includes(i.rule_id));
  const hidden = items.filter((i) => ignored.includes(i.rule_id));

  return (
    <section data-testid="season-review">
      <PageHeader
        title="Season dates from rate names"
        text="These dates were read from the rate names. Nothing is saved until you press Use. A name with no full date range is not listed."
      />
      <div className={`mb-4 flex flex-wrap items-center justify-between gap-3 p-4 ${GLASS}`}>
        <p className="text-sm text-ink-2">{shown.length} suggestion{shown.length === 1 ? "" : "s"} to review</p>
        <button className={buttonClass("primary")} disabled={shown.length === 0} onClick={() => void accept(shown)}>
          Use all for this business
        </button>
      </div>
      {message && (
        <p className="mb-3 flex flex-wrap items-center gap-3 text-sm text-success">
          {message}
          {undoId !== null && (
            <button className={buttonClass("secondary")} onClick={() => void undo()}>
              Undo this batch
            </button>
          )}
        </p>
      )}
      {error && <p role="alert" className="mb-3 text-danger">{error}</p>}

      {shown.length === 0 && <p className="text-sm text-muted">No suggestions left to review.</p>}
      {shown.length > 0 && (
        <div className={`overflow-hidden ${GLASS}`}>
          <table className="w-full border-separate border-spacing-0 text-left text-sm">
            <thead className="bg-track text-muted">
              <tr>
                <th className="p-3 font-medium">Listing</th>
                <th className="p-3 font-medium">Rate name</th>
                <th className="p-3 font-medium">Suggested start</th>
                <th className="p-3 font-medium">Suggested end</th>
                <th className="p-3 font-medium"></th>
              </tr>
            </thead>
            <tbody>
              {shown.map((row) => (
                <tr key={row.rule_id} data-testid="season-row" className="odd:bg-glass even:bg-glass">
                  <td className="border-b border-line p-3">{row.listing_name}</td>
                  <td className="border-b border-line p-3">{row.rule_name}</td>
                  <td className="border-b border-line p-3 whitespace-nowrap">{row.start}</td>
                  <td className="border-b border-line p-3 whitespace-nowrap">{row.end}</td>
                  <td className="border-b border-line p-3">
                    <div className="flex gap-2">
                      <button className={buttonClass("primary")} onClick={() => void accept([row])}>
                        Use
                      </button>
                      <button className={buttonClass("secondary")} onClick={() => setIgnored([...ignored, row.rule_id])}>
                        Ignore
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {hidden.length > 0 && (
        <div className="mt-4 text-sm text-muted">
          <p className="mb-2">Ignored for now ({hidden.length}). Nothing is saved for these.</p>
          <ul className="space-y-1">
            {hidden.map((row) => (
              <li key={row.rule_id} className="flex items-center gap-3">
                <span>{row.listing_name}: {row.rule_name}</span>
                <button className={buttonClass("secondary")} onClick={() => setIgnored(ignored.filter((id) => id !== row.rule_id))}>
                  Put back
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

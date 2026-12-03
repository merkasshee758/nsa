import { useState } from "react";
import { api, ApiError } from "../api";
import { buttonClass } from "../ui";

// What the export saved, in the same terms as the export report.
export interface ExportResult {
  file: string;
  report_file: string;
  listings_marked: number;
  counts: Record<string, number>;
  drafts: string[];
  left_out: { what: string; count: number; reason: string }[];
  adjusted: { workspace: string; was: string; now: string }[];
  notes: string[];
}

const COUNT_LABELS: [string, string][] = [
  ["workspaces", "Workspaces"],
  ["listings", "Listings"],
  ["resources", "Rooms and spaces"],
  ["rules", "Rules"],
  ["amenities", "Amenities"],
  ["identities", "Identities"],
  ["relationships", "Links"],
];

function fileName(path: string): string {
  return path.split(/[\\/]/).pop() ?? path;
}

// One export button and the result under it: the saved file, its counts, drafts, left-out items,
// or the reasons the importer would refuse it.
export function ExportAction(props: { label: string; mode: "workspaces" | "ready"; ids: number[]; disabled?: boolean }) {
  const { label, mode, ids, disabled } = props;
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<ExportResult | null>(null);
  const [error, setError] = useState<{ message: string; reasons: string[] } | null>(null);

  const run = async () => {
    setBusy(true);
    setResult(null);
    setError(null);
    try {
      setResult(await api.send<ExportResult>("POST", "/api/exports", { mode, ids }));
    } catch (problem) {
      if (problem instanceof ApiError) setError({ message: problem.message, reasons: problem.reasons });
      else setError({ message: "The export could not be run.", reasons: [] });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mb-4">
      <button className={buttonClass("primary")} disabled={busy || disabled} onClick={() => void run()}>
        {busy ? "Exporting…" : label}
      </button>
      {error && (
        <div role="alert" className="mt-3 rounded-sm border border-line bg-danger-soft p-4 text-sm text-danger">
          <p className="font-medium">{error.message}</p>
          {error.reasons.length > 0 && (
            <ul className="mt-2 list-disc pl-6">
              {error.reasons.map((reason) => (
                <li key={reason}>{reason}</li>
              ))}
            </ul>
          )}
        </div>
      )}
      {result && (
        <div data-testid="export-result" className="mt-3 rounded-sm border border-line bg-success-soft p-4 text-sm text-ink">
          <p className="font-medium text-success">Saved as {fileName(result.file)}</p>
          <p className="text-muted">Report: {fileName(result.report_file)}. {result.listings_marked} listings marked exported.</p>
          <ul className="mt-2 grid grid-cols-2 gap-x-6 md:grid-cols-4">
            {COUNT_LABELS.map(([key, text]) => (
              <li key={key}>
                {text}: {result.counts[key] ?? 0}
              </li>
            ))}
          </ul>
          <p className="mt-3 font-medium">
            Exported as draft until a cancellation policy is added ({result.drafts.length})
          </p>
          {result.drafts.length > 0 && (
            <ul className="list-disc pl-6 text-ink-2">
              {result.drafts.slice(0, 20).map((name) => (
                <li key={name}>{name}</li>
              ))}
              {result.drafts.length > 20 && <li>…and {result.drafts.length - 20} more (see the report file)</li>}
            </ul>
          )}
          <p className="mt-3 font-medium">Left out, and why</p>
          {result.left_out.length === 0 ? (
            <p className="text-muted">Nothing left out.</p>
          ) : (
            <ul className="list-disc pl-6 text-ink-2">
              {result.left_out.map((item) => (
                <li key={item.what}>
                  {item.count} {item.what}: {item.reason}
                </li>
              ))}
            </ul>
          )}
          {result.adjusted.length > 0 && (
            <>
              <p className="mt-3 font-medium">Changed so the importer accepts it (the database keeps the original)</p>
              <ul className="list-disc pl-6 text-ink-2">
                {result.adjusted.map((item) => (
                  <li key={`${item.workspace}-${item.was}-${item.now}`}>
                    '{item.was}' is sent as '{item.now}'
                  </li>
                ))}
              </ul>
            </>
          )}
          <p className="mt-3 text-muted">Checker notes (our standard, not refusals): {result.notes.length}</p>
        </div>
      )}
    </div>
  );
}

import { useEffect, useState } from "react";
import { api, uploadScrape } from "../api";
import { GLASS, PageHeader, Tag, type Tone } from "../ui";

interface Progress {
  import_id: number;
  file_name: string;
  state: string;
  processed: number | null;
  total: number | null;
  errors: number;
  message: string;
}

interface Recent {
  id: number;
  file_name: string;
  status: string;
  error_count: number;
}

export function ImportPage() {
  const [progress, setProgress] = useState<Progress | null>(null);
  const [recent, setRecent] = useState<Recent[]>([]);
  const [error, setError] = useState("");

  const loadRecent = () => {
    api.get<Recent[]>("/api/imports-recent").then(setRecent).catch(() => setRecent([]));
  };
  useEffect(loadRecent, []);

  // Keep asking the back end until the import has finished.
  useEffect(() => {
    if (!progress || progress.state !== "running") return;
    const timer = setTimeout(() => {
      api
        .get<Progress>(`/api/imports/${progress.import_id}`)
        .then((next) => {
          setProgress(next);
          if (next.state !== "running") loadRecent();
        })
        .catch((problem: Error) => setError(problem.message));
    }, 1000);
    return () => clearTimeout(timer);
  }, [progress]);

  const choose = async (file: File | undefined) => {
    if (!file) return;
    setError("");
    try {
      const started = await uploadScrape(file);
      const first = await api.get<Progress>(`/api/imports/${started.import_id}`);
      setProgress(first);
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : "The file could not be imported.");
    }
  };

  return (
    <section>
      <PageHeader title="Import a file" text="Choose a scrape file (.json). Its workspaces and listings are added to the list." />

      <label className="relative mb-6 flex min-h-80 cursor-pointer flex-col items-center justify-center gap-4 overflow-hidden rounded-lg border-2 border-dashed border-accent bg-glass p-8 text-center shadow-glass backdrop-blur hover:bg-glass-strong">
        <img src="/art/import-upload.svg" alt="" className="h-48" />
        <span className="text-lg font-semibold text-ink">Click here to choose a scrape file</span>
        <span className="text-sm text-muted">A .json file from the scraper. Nothing is changed until it is imported.</span>
        <input
          type="file"
          aria-label="Import a file"
          accept=".json,application/json"
          className="sr-only"
          onChange={(event) => choose(event.target.files?.[0])}
        />
      </label>
      {error && <p role="alert" className="mb-4 text-danger">{error}</p>}
      {progress && (
        <div className={`mb-6 p-5 ${GLASS}`}>
          <p className="font-medium text-ink">
            {progress.file_name}: {progress.state === "running" ? "importing…" : progress.state}
            {progress.total !== null && ` (${progress.processed ?? 0} of ${progress.total})`}
            {progress.errors > 0 && `, ${progress.errors} record(s) skipped`}
          </p>
          {progress.state === "done" && (
            <p className="mt-2 text-sm">
              <a className="text-ink underline underline-offset-4 hover:text-ink-2" href="#/">Open the workspaces</a>
            </p>
          )}
        </div>
      )}

      <h3 className="mb-3 text-lg font-semibold text-ink">Recent imports</h3>
      {recent.length === 0 && <p className="text-sm text-muted">No imports yet.</p>}
      <ul className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
        {recent.map((item) => (
          <li key={item.id} className={`p-4 ${GLASS}`}>
            <p className="truncate font-semibold text-ink">{item.file_name}</p>
            <div className="mt-2 flex flex-wrap items-center gap-2">
              <Tag tone={statusTone(item.status)}>{item.status}</Tag>
              {item.error_count > 0 && <span className="text-sm text-muted">{item.error_count} skipped</span>}
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}

function statusTone(status: string): Tone {
  if (status === "done") return "good";
  if (status === "running") return "info";
  if (status === "failed" || status === "error") return "bad";
  return "neutral";
}


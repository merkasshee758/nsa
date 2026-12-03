import { useEffect, useState } from "react";
import { api } from "../api";
import { buttonClass, GLASS, PageHeader, Tag, type Tone, Select } from "../ui";

interface LogItem {
  id: number;
  when: string;
  workspace: string;
  listing: string;
  action: string;
  field: string;
  old_value: string;
  new_value: string;
  file_name: string;
  record: string;
  message: string;
  error: boolean;
}

interface LogPageData {
  total: number;
  offset: number;
  limit: number;
  actions: string[];
  items: LogItem[];
}

const PAGE_SIZE = 50;

// Filters are sent in the same way to the page and to the CSV download, so the file matches what is shown.
function filterQuery(filters: Filters): URLSearchParams {
  const query = new URLSearchParams();
  if (filters.dateFrom) query.set("date_from", filters.dateFrom);
  if (filters.dateTo) query.set("date_to", filters.dateTo);
  if (filters.workspace.trim()) query.set("workspace", filters.workspace.trim());
  if (filters.action) query.set("action", filters.action);
  if (filters.errorsOnly) query.set("errors_only", "true");
  return query;
}

interface Filters {
  dateFrom: string;
  dateTo: string;
  workspace: string;
  action: string;
  errorsOnly: boolean;
}

const NO_FILTERS: Filters = { dateFrom: "", dateTo: "", workspace: "", action: "", errorsOnly: false };

export function LogPage() {
  const [filters, setFilters] = useState<Filters>(NO_FILTERS);
  const [offset, setOffset] = useState(0);
  const [data, setData] = useState<LogPageData | null>(null);
  const [error, setError] = useState("");

  // Wait a moment after typing before searching, so each keystroke does not make a request.
  useEffect(() => {
    const timer = setTimeout(() => {
      const query = filterQuery(filters);
      query.set("offset", String(offset));
      query.set("limit", String(PAGE_SIZE));
      api
        .get<LogPageData>(`/api/log?${query.toString()}`)
        .then((page) => {
          setData(page);
          setError("");
        })
        .catch((problem: Error) => setError(problem.message));
    }, 200);
    return () => clearTimeout(timer);
  }, [filters, offset]);

  const update = (change: Partial<Filters>) => {
    setFilters({ ...filters, ...change });
    setOffset(0);
  };

  const first = data && data.total > 0 ? offset + 1 : 0;
  const lastShown = data ? Math.min(offset + PAGE_SIZE, data.total) : 0;
  const csvQuery = filterQuery(filters).toString();

  return (
    <section>
      <PageHeader title="Activity log" text="Newest first. Every change, export and error is listed here." />

      <div className={`mb-4 grid grid-cols-1 gap-3 p-4 md:grid-cols-5 ${GLASS}`}>
        <label className="text-sm">
          From date
          <input type="date" className="mt-1 block w-full rounded border p-2" value={filters.dateFrom}
            onChange={(event) => update({ dateFrom: event.target.value })} />
        </label>
        <label className="text-sm">
          To date
          <input type="date" className="mt-1 block w-full rounded border p-2" value={filters.dateTo}
            onChange={(event) => update({ dateTo: event.target.value })} />
        </label>
        <label className="text-sm">
          Workspace
          <input className="mt-1 block w-full rounded border p-2" value={filters.workspace}
            onChange={(event) => update({ workspace: event.target.value })} />
        </label>
        <label className="text-sm">
          Action
          <Select value={filters.action}
            onChange={(event) => update({ action: event.target.value })}>
            <option value="">All actions</option>
            {(data?.actions ?? []).map((action) => (
              <option key={action} value={action}>{action}</option>
            ))}
          </Select>
        </label>
        <label className="flex items-end gap-2 pb-2 text-sm">
          <input type="checkbox" checked={filters.errorsOnly}
            onChange={(event) => update({ errorsOnly: event.target.checked })} />
          Errors only
        </label>
      </div>

      <div className="mb-4 flex flex-wrap items-center gap-3">
        <a className={buttonClass("primary")} href={`/api/log.csv?${csvQuery}`} download="activity-log.csv">
          Download CSV
        </a>
        <button className={buttonClass("secondary")} onClick={() => {
          setFilters(NO_FILTERS);
          setOffset(0);
        }}>
          Clear filters
        </button>
      </div>

      {error && <p role="alert" className="mb-3 text-danger">{error}</p>}
      {data && (
        <>
          <p className="mb-2 text-sm text-muted">
            Showing {first} to {lastShown} of {data.total}
          </p>
          <div className={`max-h-120 overflow-auto ${GLASS}`}>
            <table className="w-full border-separate border-spacing-0 text-left text-sm">
              <thead className="sticky top-0 z-10 bg-track text-muted backdrop-blur">
                <tr>
                  <th className="border-b border-line p-3 font-medium">When</th>
                  <th className="border-b border-line p-3 font-medium">Business</th>
                  <th className="border-b border-line p-3 font-medium">Listing</th>
                  <th className="border-b border-line p-3 font-medium">Action</th>
                  <th className="border-b border-line p-3 font-medium">What happened</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((item) => (
                  <tr key={item.id} className={`align-top ${item.error ? "bg-danger-soft" : "odd:bg-glass even:bg-glass"}`}>
                    <td className="whitespace-nowrap border-b border-line p-3 text-ink-2">{item.when}</td>
                    <td className="border-b border-line p-3">{item.workspace || "–"}</td>
                    <td className="border-b border-line p-3">{item.listing || "–"}</td>
                    <td className="border-b border-line p-3">
                      <span className="flex flex-wrap gap-1">
                        <Tag tone={actionTone(item.action, item.error)}>{item.action}</Tag>
                        {item.error && <Tag tone="bad">error</Tag>}
                      </span>
                    </td>
                    <td className={`border-b border-line p-3 ${item.error ? "text-danger" : ""}`}>
                      {item.message || (item.field ? `${item.field}: ${item.old_value} → ${item.new_value}` : "–")}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="mt-3 flex gap-2">
            <button className={buttonClass("secondary")} disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}>
              Newer
            </button>
            <button className={buttonClass("secondary")} disabled={offset + PAGE_SIZE >= data.total}
              onClick={() => setOffset(offset + PAGE_SIZE)}>
              Older
            </button>
          </p>
        </>
      )}
    </section>
  );
}

// The colour of an action's tag: errors red, exports blue, undos purple, changes amber, additions green.
function actionTone(action: string, error: boolean): Tone {
  if (error) return "bad";
  const word = action.toLowerCase();
  if (word.includes("export")) return "info";
  if (word.includes("undo")) return "info";
  if (word.includes("create") || word.includes("add") || word.includes("import")) return "good";
  if (word.includes("edit") || word.includes("change") || word.includes("update") || word.includes("set")) return "warn";
  return "neutral";
}

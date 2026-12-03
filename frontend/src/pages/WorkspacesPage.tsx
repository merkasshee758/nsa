import { useEffect, useState } from "react";
import { api } from "../api";
import { WorkspacePage } from "../types";
import { buttonClass, GLASS, INPUT_CLASS, PageHeader, ScoreRing, Tag, StatCard } from "../ui";
import { lastListing } from "../memory";
import { ExportAction } from "./ExportAction";

const PAGE_SIZE = 50;

export function WorkspacesPage() {
  const [search, setSearch] = useState("");
  const [notReady, setNotReady] = useState(false);
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<number[]>([]);
  const [data, setData] = useState<WorkspacePage | null>(null);
  const [error, setError] = useState("");
  const last = lastListing();

  // Wait a moment after typing before searching, so each keystroke does not make a request.
  useEffect(() => {
    const timer = setTimeout(() => {
      const query = new URLSearchParams({
        search,
        not_ready: String(notReady),
        offset: String(offset),
        limit: String(PAGE_SIZE),
      });
      api
        .get<WorkspacePage>(`/api/workspaces?${query.toString()}`)
        .then((page) => {
          setData(page);
          setError("");
        })
        .catch((problem: Error) => setError(problem.message));
    }, 200);
    return () => clearTimeout(timer);
  }, [search, notReady, offset]);

  const first = data && data.total > 0 ? offset + 1 : 0;
  const lastShown = data ? Math.min(offset + PAGE_SIZE, data.total) : 0;

  const totals = data?.totals ?? { businesses: 0, listings: 0, ready: 0, to_check: 0 };

  return (
    <section>
      <PageHeader
        title="Workspaces"
        text="Every business and its listings. Pick one to open it, or export it for Jouvae."
      >
        <div className="mt-4 grid grid-cols-2 gap-3 md:grid-cols-4">
          <StatCard label="Businesses" value={`${totals.businesses}`} />
          <StatCard label="Listings" value={`${totals.listings}`} />
          <StatCard label="Ready" value={`${totals.ready} of ${totals.listings}`} />
          <StatCard label="Prices to check" value={`${totals.to_check}`} />
        </div>
      </PageHeader>

      {last && (
        <p className="mb-4 text-sm">
          <a className="text-ink underline underline-offset-4 hover:text-ink-2" href={`#/listing/${last.id}`}>Reopen last listing: {last.name}</a>
        </p>
      )}

      <div className={`mb-4 flex flex-wrap items-end gap-4 p-4 ${GLASS}`}>
        <label className="block text-sm text-ink-2">
          <span className="mb-1 block">Search by name</span>
          <input
            className={`${INPUT_CLASS} w-64`}
            value={search}
            onChange={(event) => {
              setSearch(event.target.value);
              setOffset(0);
            }}
          />
        </label>
        <label className="flex items-center gap-2 pb-2 text-sm text-ink-2">
          <input
            type="checkbox"
            checked={notReady}
            onChange={(event) => {
              setNotReady(event.target.checked);
              setOffset(0);
            }}
          />
          Not ready only
        </label>
        <div className="ml-auto flex flex-wrap gap-3">
          <ExportAction
            label={`Export ${selected.length} selected workspace${selected.length === 1 ? "" : "s"}`}
            mode="workspaces"
            ids={selected}
            disabled={selected.length === 0}
          />
          <ExportAction label="Export all ready listings" mode="ready" ids={[]} />
        </div>
      </div>
      {error && <p role="alert" className="mb-3 text-danger">{error}</p>}

      {data && (
        <>
          <p className="mb-3 text-sm text-muted">
            Showing {first} to {lastShown} of {data.total}
          </p>
          <ul className="grid gap-3 md:grid-cols-2">
            {data.items.map((row) => (
              <li key={row.id} className={`flex items-center gap-4 p-4 ${GLASS}`}>
                <input
                  type="checkbox"
                  aria-label={`Select ${row.name}`}
                  checked={selected.includes(row.id)}
                  onChange={(event) =>
                    setSelected(
                      event.target.checked
                        ? [...selected, row.id]
                        : selected.filter((id) => id !== row.id),
                    )
                  }
                />
                <div className="flex h-14 w-14 shrink-0 items-center justify-center rounded-md bg-accent-soft text-lg font-bold text-ink">
                  {row.name.charAt(0).toUpperCase()}
                </div>
                <div className="min-w-0 flex-1">
                  <a className="font-semibold text-ink hover:underline" href={`#/workspace/${row.id}`}>{row.name}</a>
                  <p className="text-sm text-muted">
                    {row.country || "–"} · {row.ready} of {row.total} ready
                  </p>
                  {row.price_check > 0 && (
                    <a href={`#/prices/${row.id}`} className="mt-1 inline-block">
                      <Tag tone="warn">{row.price_check} to check</Tag>
                    </a>
                  )}
                </div>
                <ScoreRing score={row.average} />
              </li>
            ))}
          </ul>
          <p className="mt-4 flex gap-2">
            <button className={buttonClass("secondary")} disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}>
              Previous page
            </button>
            <button className={buttonClass("secondary")} disabled={offset + PAGE_SIZE >= data.total} onClick={() => setOffset(offset + PAGE_SIZE)}>
              Next page
            </button>
          </p>
        </>
      )}
    </section>
  );
}


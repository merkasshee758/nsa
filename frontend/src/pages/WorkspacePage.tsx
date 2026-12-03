import { useEffect, useState } from "react";
import { api, ApiError } from "../api";
import { WorkspaceDetail, WorkspaceListing, WorkspaceListingsPage } from "../types";
import { buttonClass, Card, INPUT_CLASS, percent, Select } from "../ui";
import { ExportAction } from "./ExportAction";
import { PeopleCard } from "./PeopleCard";
import { ScoreRing } from "./ListingDashboard";
import { TypeIcon, typeText } from "./icons";
import { VillaPanel } from "./VillaPanel";

const PAGE_SIZE = 24;
type StatusFilter = "all" | "ready" | "not_ready";
type Photos = WorkspaceDetail["photos"];

export function WorkspacePage({ id }: { id: number }) {
  const [data, setData] = useState<WorkspaceDetail | null>(null);
  const [error, setError] = useState("");
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState<StatusFilter>("all");
  const [type, setType] = useState("");
  const [offset, setOffset] = useState(0);
  const [listings, setListings] = useState<WorkspaceListingsPage | null>(null);
  const [listingError, setListingError] = useState("");
  const [refresh, setRefresh] = useState(0);

  const load = () =>
    api
      .get<WorkspaceDetail>(`/api/workspaces/${id}`)
      .then(setData)
      .catch((problem: Error) => setError(problem.message));

  useEffect(() => {
    void load();
    // load depends only on the workspace id.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  // The listings are searched, filtered and paged on the server. Wait a moment after typing, as the Workspaces page does.
  useEffect(() => {
    const timer = setTimeout(() => {
      const query = new URLSearchParams({
        search,
        status,
        type,
        offset: String(offset),
        limit: String(PAGE_SIZE),
      });
      api
        .get<WorkspaceListingsPage>(`/api/workspaces/${id}/listings?${query.toString()}`)
        .then((page) => {
          setListings(page);
          setListingError("");
        })
        .catch((problem: Error) => setListingError(problem.message));
    }, 200);
    return () => clearTimeout(timer);
  }, [id, search, status, type, offset, refresh]);

  // After a change (a photo or a villa), reload the workspace and the listing cards.
  const reloadAll = () => {
    void load();
    setRefresh((n) => n + 1);
  };

  if (error) return <p role="alert">{error}</p>;
  if (!data) return <p>Loading…</p>;

  const lastShown = listings ? Math.min(offset + PAGE_SIZE, listings.total) : 0;

  return (
    <section>
      <p>
        <a className="text-ink underline underline-offset-4 hover:text-ink-2" href="#/">
          ← Back to all workspaces
        </a>
      </p>
      <h2 className="mb-1 text-2xl font-semibold text-ink">{data.name}</h2>
      <p className="mb-4 text-ink-2">
        {data.country && <>Country: {data.country}. </>}
        {data.ready} of {data.total} listings ready. Average score {percent(data.average)}.
      </p>
      <div className="mb-6">
        <ExportAction label="Export this business" mode="workspaces" ids={[data.id]} />
      </div>

      <PhotosPanel workspaceId={data.id} photos={data.photos} onChanged={reloadAll} />

      <VillaPanel workspaceId={data.id} onChanged={reloadAll} />

      <Card title="Season dates from rate names" hint="Some rate names say their dates, for example “May 1 - Nov 18th”. Review them here; nothing is saved until you accept it.">
        <a className="text-ink underline underline-offset-4 hover:text-ink-2" href={`#/season-dates/${data.id}`}>Review season dates</a>
      </Card>

      <Card title="Identities" hint="Everyone in this business with a role: owner, administrator, manager, member or viewer. An owner is needed before a listing is ready. Each change can be undone.">
        <PeopleCard workspaceId={data.id} people={data.people} history={data.people_history} onChanged={load} />
      </Card>

      <Card title="Listings" hint="Each card shows the listing's score and the first thing still missing. Search, filters and paging run on the server, so large workspaces stay quick.">
        <div className="mb-4 flex flex-wrap items-end gap-4">
          <label className="block text-sm text-ink-2">
            <span className="mb-1 block">Search listings</span>
            <input
              className={INPUT_CLASS}
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setOffset(0);
              }}
            />
          </label>
          <label className="block text-sm text-ink-2">
            <span className="mb-1 block">Status</span>
            <Select value={status}
              onChange={(e) => {
                setStatus(e.target.value as StatusFilter);
                setOffset(0);
              }}
            >
              <option value="all">All</option>
              <option value="ready">Ready</option>
              <option value="not_ready">Not ready</option>
            </Select>
          </label>
          <label className="block text-sm text-ink-2">
            <span className="mb-1 block">Type</span>
            <Select value={type}
              onChange={(e) => {
                setType(e.target.value);
                setOffset(0);
              }}
            >
              <option value="">All types</option>
              {(listings?.types ?? []).map((t) => (
                <option key={t} value={t}>
                  {t}
                </option>
              ))}
            </Select>
          </label>
          <div className="ml-auto text-sm text-muted">
            {!listings
              ? "Loading…"
              : listings.total === 0
                ? "No listings match"
                : `Showing ${offset + 1} to ${lastShown} of ${listings.total}`}
            <button className={`${buttonClass("secondary")} ml-3`} disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}>
              Previous
            </button>
            <button
              className={`${buttonClass("secondary")} ml-2`}
              disabled={!listings || offset + PAGE_SIZE >= listings.total}
              onClick={() => setOffset(offset + PAGE_SIZE)}
            >
              Next
            </button>
          </div>
        </div>
        {listingError && (
          <p role="alert" className="mb-3 text-sm text-danger">
            {listingError}
          </p>
        )}
        <ul data-testid="listing-grid" className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {(listings?.items ?? []).map((listing) => (
            <ListingCard key={listing.id} listing={listing} />
          ))}
        </ul>
      </Card>
    </section>
  );
}

function ListingCard({ listing }: { listing: WorkspaceListing }) {
  return (
    <li>
      <a
        href={`#/listing/${listing.id}`}
        data-testid="listing-card"
        className="flex h-full items-center gap-4 rounded-md border border-line bg-glass-strong p-4 shadow-glass hover:border-accent hover:shadow"
      >
        <ScoreRing score={listing.score} ready={listing.status === "ready"} size={84}>
          {listing.cover_url ? (
            <img src={listing.cover_url} alt="" className="h-14 w-14 rounded-pill object-cover" />
          ) : (
            <TypeIcon category={listing.category} listingType={listing.listing_type} dwelling={listing.dwelling} className="h-7 w-7 text-ink-2" />
          )}
        </ScoreRing>
        <div className="min-w-0">
          <div className="truncate font-semibold text-ink">{listing.name}</div>
          <div className="text-xs text-muted">{typeText(listing)}</div>
          <div className="text-sm text-ink">
            Score <span className="font-semibold">{percent(listing.score)}</span>
          </div>
          <div className="truncate text-xs text-warn">
            {listing.top_missing[0] ? `Missing: ${listing.top_missing[0]}` : "Nothing missing"}
          </div>
        </div>
      </a>
    </li>
  );
}

// Photo permissions across the workspace, and the one-step "mark all allowed" with confirmation and undo.
function PhotosPanel(props: { workspaceId: number; photos: Photos; onChanged: () => void }) {
  const { workspaceId, photos, onChanged } = props;
  const [step, setStep] = useState<"idle" | "confirm" | "done">("idle");
  const [result, setResult] = useState<{ action_id: number | null; photos: number; listings: number } | null>(null);
  const [message, setMessage] = useState("");

  const allow = async () => {
    try {
      const done = await api.send<{ action_id: number | null; photos: number; listings: number }>(
        "POST",
        `/api/workspaces/${workspaceId}/photos/allow-all`,
      );
      onChanged();
      if (done.photos === 0) {
        setStep("idle");
        setMessage("No photo was waiting. Every photo is already allowed or not allowed.");
        return;
      }
      setResult(done);
      setStep("done");
      setMessage("");
    } catch (problem) {
      setMessage(problem instanceof ApiError || problem instanceof Error ? problem.message : "Not done");
      setStep("idle");
    }
  };
  const undo = async () => {
    if (!result?.action_id) return;
    try {
      await api.send("POST", `/api/bulk-actions/${result.action_id}/undo`);
      setMessage("Undone: those photos are back to not set.");
      setStep("idle");
      setResult(null);
      onChanged();
    } catch (problem) {
      setMessage(problem instanceof Error ? problem.message : "Not undone");
    }
  };

  return (
    <Card title="Photos" hint="A photo counts only when it is allowed for launch. Airbnb photos are never changed by the button below.">
      <p data-testid="photo-counts" className="mb-3 text-sm text-ink">
        {photos.allowed} allowed · {photos.not_set} not set · {photos.not_allowed} not allowed
      </p>
      {step === "idle" && (
        <button className={buttonClass("primary")} disabled={photos.not_set === 0} onClick={() => setStep("confirm")}>
          Mark all photos in this workspace as allowed
        </button>
      )}
      {step === "confirm" && (
        <div role="dialog" aria-label="Confirm marking photos" className="rounded-sm bg-warn-soft p-4">
          <p className="mb-3 text-sm text-ink">
            This marks the {photos.not_set} photo{photos.not_set === 1 ? " that is" : "s that are"} not set as allowed for
            launch. The {photos.not_allowed} not-allowed photo{photos.not_allowed === 1 ? "" : "s"} stay as they are. You can
            undo it straight after.
          </p>
          <button className={buttonClass("primary")} onClick={() => void allow()}>
            Yes, mark them allowed
          </button>{" "}
          <button className={buttonClass("secondary")} onClick={() => setStep("idle")}>
            Cancel
          </button>
        </div>
      )}
      {step === "done" && result && (
        <div className="rounded-sm bg-success-soft p-4 text-sm text-success">
          {result.photos} photo{result.photos === 1 ? "" : "s"} marked allowed on {result.listings} listing
          {result.listings === 1 ? "" : "s"}.{" "}
          {result.action_id && (
            <button className={buttonClass("secondary")} onClick={() => void undo()}>
              Undo this
            </button>
          )}
        </div>
      )}
      {message && <p className="mt-2 text-sm text-ink-2">{message}</p>}
    </Card>
  );
}

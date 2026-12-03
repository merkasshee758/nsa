import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { buttonClass, GLASS, PageHeader, Tag } from "../ui";
import { PriceCheckPage as PriceData, PriceItem } from "../types";

// Prices that may be wrong, one section per workspace. Nothing is changed until a button is pressed,
// and every button change is logged and can be undone from the listing's History.
export function PriceCheckPage(props: { workspaceId: number | null }) {
  const [data, setData] = useState<PriceData | null>(null);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  // The duplicate waiting for confirmation, as "listing-link". Nothing is merged until it is confirmed.
  const [confirming, setConfirming] = useState<string | null>(null);

  const load = useCallback(() => {
    const query = props.workspaceId === null ? "" : `?workspace_id=${props.workspaceId}`;
    api
      .get<PriceData>(`/api/price-check${query}`)
      .then((page) => {
        setData(page);
        setError("");
      })
      .catch((problem: Error) => setError(problem.message));
  }, [props.workspaceId]);

  useEffect(load, [load]);

  const act = async (label: string, method: string, url: string, body?: unknown) => {
    try {
      await api.send(method, url, body);
      setNote(`${label}. Undo it from the listing’s History.`);
      setError("");
      load();
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : "The change was refused.");
    }
  };

  return (
    <section data-testid="price-check-page">
      <PageHeader
        title="Price check"
        text="These prices may be wrong. Nothing is changed until you press a button. A price the team has checked is not shown again."
      />
      {props.workspaceId !== null && (
        <p className="mb-4 text-sm">
          <a href="#/prices">Show every business</a>
        </p>
      )}
      {error && <p role="alert" className="mb-4 text-danger">{error}</p>}
      {note && !error && <p className="mb-4 text-sm text-success">{note}</p>}
      {data && data.total === 0 && <p>No open price checks.</p>}
      {data &&
        data.sections.map((section) => (
          <div key={section.id} data-testid={`price-section-${section.id}`} className={`mb-6 p-6 ${GLASS}`}>
            <h3 className="text-lg font-semibold text-ink">{section.name}</h3>
            <p className="mb-4 text-sm text-muted">{section.items.length} to check</p>
            <ul className="space-y-3">
              {section.items.map((item) => (
                <FlagItem
                  key={`${item.listing_id}-${item.rule_id}-${item.flag}`}
                  item={item}
                  confirming={confirming === `${item.listing_id}-${item.link_id}`}
                  onStartMerge={() => setConfirming(`${item.listing_id}-${item.link_id}`)}
                  onCancelMerge={() => setConfirming(null)}
                  onKeep={() =>
                    void act("Marked as checked", "POST", `/api/listings/${item.listing_id}/price-checks`, {
                      rule_id: item.rule_id,
                      flag: item.flag,
                    })
                  }
                  onUnlink={() =>
                    void act("Unlinked from this listing", "DELETE", `/api/listings/${item.listing_id}/rule-links/${item.link_id}`)
                  }
                  onMerge={() => {
                    setConfirming(null);
                    void act(
                      "Duplicate merged away from this listing",
                      "POST",
                      `/api/listings/${item.listing_id}/rule-links/${item.link_id}/merge-duplicate`,
                    );
                  }}
                />
              ))}
            </ul>
          </div>
        ))}
    </section>
  );
}

function FlagItem(props: {
  item: PriceItem;
  confirming: boolean;
  onStartMerge: () => void;
  onCancelMerge: () => void;
  onKeep: () => void;
  onUnlink: () => void;
  onMerge: () => void;
}) {
  const { item, confirming } = props;
  const price = `${item.amount} ${item.currency ?? ""} ${item.frequency ?? ""}`.trim();
  return (
    <li data-testid="flag-item" className="rounded-md border border-glass-line bg-glass-strong p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="text-sm text-ink">
          <div>
            <span className="font-semibold">{item.listing_name}</span> — “{item.rule_name}” at {price}
          </div>
          <div className="mt-1 flex flex-wrap items-center gap-2">
            <Tag tone={item.flag === "possible_duplicate" ? "warn" : "info"}>{item.title}</Tag>
            {item.importer_unsafe && <Tag tone="bad">importer-unsafe</Tag>}
          </div>
          <div className="text-muted">{item.why}</div>
        </div>
        <div className="flex shrink-0 flex-wrap gap-2">
          <button className={buttonClass("primary")} onClick={props.onKeep}>
            Keep
          </button>
          <button className={buttonClass("secondary")} onClick={props.onUnlink}>
            Unlink from this listing
          </button>
          {item.flag === "possible_duplicate" && !confirming && (
            <button className={buttonClass("secondary")} onClick={props.onStartMerge}>
              Merge duplicate
            </button>
          )}
        </div>
      </div>
      {confirming && item.flag === "possible_duplicate" && (
        <div className="mt-4 rounded-md border border-line bg-warn-soft p-4">
          <p className="mb-3 text-sm text-ink">
            Check both prices. Merging removes the first one from this listing only. The second one stays.
          </p>
          <table className="mb-3 w-full text-left text-sm">
            <thead>
              <tr className="text-muted">
                <th className="py-1 font-medium"></th>
                <th className="py-1 font-medium">Removed from this listing</th>
                <th className="py-1 font-medium">Kept</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td className="py-1 text-muted">Name</td>
                <td className="py-1">{item.rule_name}</td>
                <td className="py-1">{item.keeper_name}</td>
              </tr>
              <tr>
                <td className="py-1 text-muted">Amount</td>
                <td className="py-1">{item.amount} {item.currency}</td>
                <td className="py-1">{item.keeper_amount} {item.currency}</td>
              </tr>
              <tr>
                <td className="py-1 text-muted">Charged</td>
                <td className="py-1">{item.frequency}</td>
                <td className="py-1">{item.keeper_frequency}</td>
              </tr>
              <tr>
                <td className="py-1 text-muted">Season</td>
                <td className="py-1">{item.season}</td>
                <td className="py-1">{item.keeper_season}</td>
              </tr>
            </tbody>
          </table>
          <div className="flex gap-2">
            <button className={buttonClass("primary")} onClick={props.onMerge}>
              Confirm merge
            </button>
            <button className={buttonClass("secondary")} onClick={props.onCancelMerge}>
              Cancel
            </button>
          </div>
        </div>
      )}
    </li>
  );
}

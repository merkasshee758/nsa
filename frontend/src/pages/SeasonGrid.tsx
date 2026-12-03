import { RuleLink } from "../types";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

// Reads the month from a season date such as "2026-12-15", "12-15" or "15/12". Returns null if it cannot be read.
export function monthOf(text: string | null): number | null {
  if (!text) return null;
  const iso = /(\d{4})-(\d{1,2})-(\d{1,2})/.exec(text) ?? /^(\d{1,2})-(\d{1,2})$/.exec(text.trim());
  if (iso) {
    const month = Number(iso.length === 4 ? iso[2] : iso[1]);
    return month >= 1 && month <= 12 ? month : null;
  }
  const slash = /^(\d{1,2})\/(\d{1,2})$/.exec(text.trim());
  if (slash) {
    const month = Number(slash[2]);
    return month >= 1 && month <= 12 ? month : null;
  }
  return null;
}

// True when the month falls inside the season. A season may run over the year end (for example Dec to Mar).
export function inSeason(month: number, start: number, end: number): boolean {
  return start <= end ? month >= start && month <= end : month >= start || month <= end;
}

// One row per price: the months its season covers. A price with no readable season dates is shown as text.
export function SeasonGrid(props: { prices: RuleLink[] }) {
  const { prices } = props;
  if (prices.length === 0) return null;
  return (
    <div className="overflow-x-auto">
      <table data-testid="season-grid" className="w-full border-separate border-spacing-1 text-xs">
        <thead>
          <tr>
            <th className="w-48 text-left font-medium text-muted">Price</th>
            {MONTHS.map((m) => (
              <th key={m} className="font-medium text-muted">
                {m}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {prices.map((rule) => {
            const start = monthOf(rule.season_start);
            const end = monthOf(rule.season_end);
            const dated = start !== null && end !== null;
            return (
              <tr key={rule.link_id}>
                <td className="pr-2 align-middle text-ink">
                  <div className="font-medium">{rule.name}</div>
                  <div className="text-muted">
                    {rule.amount ? `$${rule.amount}` : "no amount"} · {rule.frequency ?? "no frequency"}
                  </div>
                </td>
                {dated ? (
                  MONTHS.map((_, index) => (
                    <td
                      key={index}
                      data-season={inSeason(index + 1, start, end) ? "on" : "off"}
                      className={`h-7 rounded ${inSeason(index + 1, start, end) ? "bg-accent" : "bg-track"}`}
                    />
                  ))
                ) : (
                  <td colSpan={12} className="text-muted">
                    {rule.season_start || rule.season_end
                      ? "Season dates cannot be read as months"
                      : "No season dates set"}
                  </td>
                )}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

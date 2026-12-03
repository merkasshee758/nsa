import { CheckItem } from "../types";
import { percent } from "../ui";

// The slim bar pinned to the top of the listing page. Red under 50, amber from 50 to 99,
// and green only when every required item passes (the listing is ready).
export function ScoreBar(props: { score: number | null; ready: boolean }) {
  const value = props.score ?? 0;
  const colour = props.ready ? "bg-success" : value < 50 ? "bg-danger" : "bg-warn";
  return (
    <div className="sticky top-0 z-20 -mx-8 mb-6 border-b border-line bg-track px-8 py-3 backdrop-blur">
      <div className="flex items-center gap-4">
        <span className="w-16 text-sm font-medium text-ink-2">Score</span>
        <div
          role="progressbar"
          aria-label="Score"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={value}
          className="h-3 flex-1 overflow-hidden rounded-pill bg-track"
        >
          <div
            data-testid="score-fill"
            className={`h-full rounded-pill transition-all duration-700 ease-out ${colour}`}
            style={{ width: `${value}%` }}
          />
        </div>
        <span className="w-14 text-right text-lg font-bold text-ink">{percent(props.score)}</span>
      </div>
    </div>
  );
}

// Every item on the score list: whether it passes and how many points it is worth.
export function ScorePanel(props: { checks: CheckItem[]; score: number | null }) {
  const earned = props.checks.filter((c) => c.passed).reduce((sum, c) => sum + c.points, 0);
  return (
    <details className="mb-6 rounded-md border border-glass-line bg-glass p-6 shadow-glass backdrop-blur-md">
      <summary className="cursor-pointer text-lg font-semibold text-ink">How the score works</summary>
      <p className="mb-4 mt-2 text-sm text-muted">
        Required items share 70 points, and nice-to-have items share 30. Each item is worth the points shown. The score
        is the points earned, rounded. The listing is ready only when every required item passes.
      </p>
      <table className="w-full text-left text-sm">
        <thead>
          <tr className="border-b border-line text-muted">
            <th className="py-2 font-medium">Item</th>
            <th className="py-2 font-medium">Type</th>
            <th className="py-2 font-medium">Passes?</th>
            <th className="py-2 text-right font-medium">Points</th>
          </tr>
        </thead>
        <tbody>
          {props.checks.map((c) => (
            <tr key={c.key} className="border-b border-line">
              <td className="py-2 text-ink">{c.passed ? c.name : c.missing}</td>
              <td className="py-2 text-muted">{c.required ? "Required" : "Nice to have"}</td>
              <td className={`py-2 ${c.passed ? "text-success" : "text-danger"}`}>{c.passed ? "✓ yes" : "✗ no"}</td>
              <td className="py-2 text-right text-ink">
                {c.passed ? c.points : 0} of {c.points}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-3 text-sm text-muted">
        Points earned: {earned.toFixed(1)} → score {props.score === null ? "–" : `${props.score}%`}
      </p>
    </details>
  );
}

import { useState } from "react";
import {
  Button,
  Card,
  DayCell,
  EmptyState,
  Field,
  LoadingSkeleton,
  Select,
  PageHeader,
  ProgressBar,
  RecordRow,
  ScoreRing,
  SelectField,
  SidePanel,
  StatCard,
  Table,
  Tag,
  Td,
  Th,
  TextField,
  type Tone,
} from "../ui";

// Every token and component, in every state it has. Open it at #/style-guide. See docs/DESIGN.md.
const COLOURS = [
  ["page-b", "bg-page-b"],
  ["glass", "bg-glass"],
  ["glass-strong", "bg-glass-strong"],
  ["surface", "bg-surface"],
  ["line", "bg-line"],
  ["ink", "bg-ink"],
  ["ink-2", "bg-ink-2"],
  ["muted", "bg-muted"],
  ["inverse", "bg-inverse"],
  ["pin-hq", "bg-pin-hq"],
  ["pin-where", "bg-pin-where"],
  ["pin-meeting", "bg-pin-meeting"],
  ["pin-pickup", "bg-pin-pickup"],
  ["pin-dropoff", "bg-pin-dropoff"],
  ["accent", "bg-accent"],
  ["accent-soft", "bg-accent-soft"],
  ["success", "bg-success"],
  ["warn", "bg-warn"],
  ["danger", "bg-danger"],
  ["season-1", "bg-season-1"],
  ["season-2", "bg-season-2"],
  ["season-3", "bg-season-3"],
  ["season-4", "bg-season-4"],
  ["season-5", "bg-season-5"],
  ["season-6", "bg-season-6"],
] as const;

const TYPE = [
  ["text-xs", "12 px. Captions and the as-of line"],
  ["text-sm", "14 px. Body, labels and table cells"],
  ["text-base", "16 px. Airy body and touch inputs"],
  ["text-lg", "20 px. Card titles"],
  ["text-xl", "24 px. Small-screen page titles"],
  ["text-2xl", "28 px. Page titles and stat values"],
] as const;

const TONES: Tone[] = ["good", "warn", "bad", "info", "neutral"];

// Full class names, so Tailwind can see them. The number is the step on the 4 px scale.
const SPACE = [
  ["1", "size-1"],
  ["2", "size-2"],
  ["3", "size-3"],
  ["4", "size-4"],
  ["5", "size-5"],
  ["6", "size-6"],
  ["8", "size-8"],
  ["12", "size-12"],
] as const;

export function StyleGuide() {
  const [name, setName] = useState("Bay House");
  const [season, setSeason] = useState("low");
  const [busy, setBusy] = useState(false);
  return (
    <section data-testid="style-guide" className="max-w-page space-y-2">
      <PageHeader
        title="Style guide"
        text="Every colour, size and component the app uses, in every state. A page that uses anything else fails the token check."
      />

      <Card title="Colour" hint="Each swatch is a token. Text on glass must pass 4.5 to 1 contrast.">
        <ul className="grid grid-cols-2 gap-3 md:grid-cols-4 lg:grid-cols-6" aria-label="Colour tokens">
          {COLOURS.map(([label, cls]) => (
            <li key={label} className="rounded-md border border-line bg-glass p-3">
              <span className={`mb-2 block h-10 rounded-sm border border-line ${cls}`} aria-hidden="true" />
              <span className="text-xs text-ink-2">{label}</span>
            </li>
          ))}
        </ul>
      </Card>

      <Card title="Type" hint="Six sizes. Headings tighten, labels and ALL CAPS open up.">
        <ul className="space-y-2">
          {TYPE.map(([cls, text]) => (
            <li key={cls} className="flex flex-wrap items-baseline gap-4">
              <span className={`${cls} font-medium text-ink`}>The quick brown villa</span>
              <span className="text-xs text-muted">{text}</span>
            </li>
          ))}
          <li className="text-xs font-medium uppercase tracking-wide text-ink-2">Label in capitals</li>
        </ul>
      </Card>

      <Card title="Space, radius and shadow" hint="Spacing is a 4 px grid. Radius is 8, 14 and 20 px, or a pill.">
        <div className="flex flex-wrap items-end gap-4">
          {SPACE.map(([n, cls]) => (
            <div key={n} className="flex flex-col items-center gap-1 text-xs text-ink-2">
              <span className={`block bg-accent-soft ${cls}`} aria-hidden="true" />
              <span>{n}</span>
            </div>
          ))}
          <div className="rounded-sm border border-line bg-glass p-3 text-xs">radius-sm 8</div>
          <div className="rounded-md border border-line bg-glass p-3 text-xs">radius-md 14</div>
          <div className="rounded-lg border border-line bg-glass p-3 text-xs">radius-lg 20</div>
          <div className="rounded-pill border border-line bg-glass px-3 py-1 text-xs">pill</div>
          <div className="rounded-md bg-glass-strong p-3 text-xs shadow-raised">raised</div>
          <div className="rounded-md bg-glass-strong p-3 text-xs shadow-glass">glass</div>
        </div>
      </Card>

      <Card title="Buttons" hint="Four kinds. A busy button keeps its label and its place in the tab order.">
        <div className="flex flex-wrap items-center gap-3">
          <Button kind="primary">Save changes</Button>
          <Button kind="secondary">Cancel</Button>
          <Button kind="quiet">Show every business</Button>
          <Button kind="danger">Delete this season</Button>
          <Button kind="primary" busy busyLabel="Saving…">
            Save changes
          </Button>
          <Button kind="primary" disabled>
            Use these dates
          </Button>
          <p className="text-sm text-muted">Disabled? Say why next to it: "Choose a rate to continue."</p>
        </div>
        <div className="mt-4 flex flex-wrap items-center gap-3">
          <Button kind="secondary" busy={busy} busyLabel="Saving…" onClick={() => {
            setBusy(true);
            window.setTimeout(() => setBusy(false), 1200);
          }}>
            Try a save
          </Button>
          <p role="status" className="text-sm text-success">Saved. Click "Try a save" again to see the busy state.</p>
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-3">
          <p role="alert" className="text-sm text-danger">Not saved: the price must be a whole number. Keep what you typed, then try again.</p>
        </div>
      </Card>

      <Card title="Tags" hint="Every status has a word. The colour only repeats it.">
        <div className="flex flex-wrap gap-2">
          {TONES.map((tone) => (
            <Tag key={tone} tone={tone}>
              {tone === "good" ? "Live" : tone === "warn" ? "Needs a look" : tone === "bad" ? "Failed" : tone === "info" ? "Season" : "Draft"}
            </Tag>
          ))}
        </div>
      </Card>

      <Card title="Score ring and progress" hint="A score from 0 to 100, with its number inside the ring.">
        <div className="flex flex-wrap items-center gap-6">
          <ScoreRing score={null} />
          <ScoreRing score={20} />
          <ScoreRing score={64} size={64} />
          <ScoreRing score={100} size={40} />
          <div className="w-64 space-y-3">
            <ProgressBar value={0} label="Nothing yet" />
            <ProgressBar value={45} label="Partly done" />
            <ProgressBar value={100} label="Done" />
          </div>
        </div>
      </Card>

      <Card title="Stat cards" hint="A label, the value, the period, and a change with a word and an arrow.">
        <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
          <StatCard label="Listings" value="27" period="All businesses" />
          <StatCard label="Ready" value="0 of 27" change="▲ 4 since last week" changeTone="good" />
          <StatCard label="Prices to check" value="6" change="▼ 2 since last week" changeTone="bad" />
        </div>
      </Card>

      <Card title="Fields" hint="Labels sit above the box. Changes save as you type and when you leave the box.">
        <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
          <TextField label="Business name" value={name} onSave={setName} hint="Shown on exports." />
          <Field label="Guests" error="Enter a number, for example 4.">
            <input className="h-10 w-full rounded-sm border border-danger bg-glass-strong px-3 text-sm text-ink" defaultValue="four" />
          </Field>
          <Field label="Select, with the arrow 12 px from the edge">
            <Select defaultValue="first">
              <option value="first">First choice</option>
              <option value="second">A longer second choice</option>
            </Select>
          </Field>
          <SelectField
            label="Season"
            value={season}
            options={[
              { value: "low", label: "Low season" },
              { value: "high", label: "High season" },
            ]}
            onChange={setSeason}
          />
        </div>
      </Card>

      <Card title="Table" hint="Numbers on the right. Long values end in an ellipsis and keep the full text in the tooltip.">
        <Table label="Example rates">
          <thead>
            <tr>
              <Th>Rate name</Th>
              <Th numeric>Amount</Th>
              <Th>Status</Th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <Td>Low season weekly rate, 1 to 6 people</Td>
              <Td numeric>$6,720</Td>
              <Td>
                <Tag tone="warn">Needs dates</Tag>
              </Td>
            </tr>
            <tr>
              <Td title="Villa Kalorama, a very long rate name that does not fit in one line of the table">
                Villa Kalorama, a very long rate name that does not fit in one line of the table
              </Td>
              <Td numeric>$12,000</Td>
              <Td>
                <Tag tone="good">Live</Tag>
              </Td>
            </tr>
          </tbody>
        </Table>
      </Card>

      <Card title="Records" hint="Name, status, one to three facts, and one action.">
        <ul className="space-y-2">
          <RecordRow
            name="Bay House"
            status={{ label: "Ready", tone: "good" }}
            facts={["Villa", "3 rooms", "Score 64%"]}
            action={<Button kind="secondary">Open</Button>}
          />
          <RecordRow name="Hill House" status={{ label: "To check", tone: "warn" }} facts={["Villa", "2 prices to check"]} />
        </ul>
      </Card>

      <Card title="Calendar day" hint="A selected day is solid accent; days in a range are soft accent. Season bars sit on top.">
        <div className="grid max-w-xl grid-cols-4 gap-2">
          <DayCell day={3} label="3 March, $150" price="$150" />
          <DayCell day={4} label="4 March, today, $150" price="$150" today />
          <DayCell day={5} label="5 March, outside the month" price="$150" outside />
          <DayCell day={6} label="6 March, selected, $150" price="$150" selected />
          <DayCell day={7} label="7 March, in a range, $150" price="$150" inRange />
          <DayCell day={8} label="8 March, high season, $520" price="$520" season="High season" />
          <DayCell day={9} label="9 March, weekend, $200" price="$200" />
          <DayCell day={10} label="10 March, no price yet" />
        </div>
      </Card>

      <Card title="Side panel" hint="Opens beside the work. It has a title and a Close button.">
        <div className="flex flex-wrap gap-4">
          <SidePanel title="Season: Low season" onClose={() => undefined}>
            <p className="text-sm text-ink-2">Settings for the season go here.</p>
          </SidePanel>
        </div>
      </Card>

      <Card title="Empty and loading" hint="Every list has a loading state and an empty state with the first action.">
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <EmptyState
            title="No seasons yet"
            text="A season sets a different price for a set of dates. Add one, or read the dates from the rate names."
            action={<Button kind="primary">Add a season</Button>}
          />
          <LoadingSkeleton label="Loading the calendar" rows={4} />
        </div>
      </Card>
    </section>
  );
}

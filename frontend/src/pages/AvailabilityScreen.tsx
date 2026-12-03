import { buttonClass, TextField } from "../ui";
import { ListingDetail, Room, RuleLink } from "../types";

type Send = (method: string, url: string, body?: unknown, what?: string) => Promise<boolean>;

// The check-in and check-out times are kept on one availability rule. Read it back if it is there.
function timesRule(rules: RuleLink[]): RuleLink | undefined {
  return rules.find((r) => r.check_in_time || r.check_out_time);
}

// The guests each place holds, and the check-in and check-out times. Used in the Availability settings.
export function AvailabilitySettings(props: { detail: ListingDetail; base: string; send: Send }) {
  const { detail, base, send } = props;
  const buildings: Room[] = detail.resources;
  const times = timesRule(detail.rules);
  return (
    <div className="space-y-4" data-testid="availability-settings">
      <div>
        <p className="mb-2 text-sm font-medium text-ink">Guests</p>
        {buildings.length === 0 && <p className="text-sm text-muted">No places are linked to this listing yet.</p>}
        <div className="space-y-3">
          {buildings.map((building) => (
            <TextField
              key={building.id}
              label={`Guests in ${building.name}`}
              value={building.capacity == null ? "" : String(building.capacity)}
              onSave={(value) => void send("PATCH", `${base}/resources/${building.id}/capacity`, { guests: value }, "guests")}
            />
          ))}
        </div>
      </div>
      <div>
        <p className="mb-2 text-sm font-medium text-ink">Check-in and check-out</p>
        <div className="flex flex-wrap gap-3">
          <TextField
            label="Check-in time"
            value={times?.check_in_time ?? ""}
            placeholder="15:00"
            onSave={(value) => void send("PATCH", `${base}/times`, { check_in: value, check_out: times?.check_out_time ?? "" }, "times")}
          />
          <TextField
            label="Check-out time"
            value={times?.check_out_time ?? ""}
            placeholder="11:00"
            onSave={(value) => void send("PATCH", `${base}/times`, { check_in: times?.check_in_time ?? "", check_out: value }, "times")}
          />
        </div>
      </div>
      <p className={buttonClass("secondary") + " inline-block text-xs"}>Changes save as you type.</p>
    </div>
  );
}

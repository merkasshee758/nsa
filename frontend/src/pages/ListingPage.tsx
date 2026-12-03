import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { api, dropOnListing } from "../api";
import { CheckItem, ListingDetail, Room, WorkspaceListing, WorkspaceListingsPage } from "../types";
import { buttonClass, Card, GLASS, INPUT_CLASS, LongTextField, Modal, SaveContext, Select, SelectField, Table, Tag, Td, TextField, Th, type Track, percent, useAutosave, when } from "../ui";
import { rememberListing } from "../memory";
import { AmenityEditor, CUSTOM_KEY, CatalogItem, CustomDetail, CustomDetailRows, DetailFields, customToSend, detailsSummary, detailsToFields, fieldsToDetails } from "./AmenityFields";
import { AddPolicyForm, KIND_LABELS, PolicyQuestions, PolicyValues, answersFromRule } from "./PolicyForm";
import { ScorePanel } from "./ScoreBar";
import { PhotosCard } from "./PhotosCard";
import { LocationsCard } from "./LocationsCard";
import { confirmLeave } from "../ui/useLeaveGuard";
import { ListingDashboard } from "./ListingDashboard";
import { SECTIONS } from "./listingSections";
import { PeopleCard } from "./PeopleCard";
import { CalendarPricingScreen } from "./CalendarPricingScreen";
import { SPACE_TYPES, plainLabel } from "./labels";
import { RoomsFromDescription, SpaceAttributes } from "./RoomFields";

// Sends one change to the back end. Returns true when it was saved.
// `what` says what the change was, so the page can explain a score that did not move.
type Send = (method: string, url: string, body?: unknown, what?: string) => Promise<boolean>;
type Status = { kind: "idle" | "saving" | "saved" | "error"; text: string };
type Banner = { text: string; fixed: string[]; reason: string | null };

const NO_SAVE_YET: Status = { kind: "idle", text: "No changes yet" };

function timeNow(): string {
  return new Date().toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
}

// Explains the score change after a save: what moved, what was fixed, and why it did not move.
function explain(before: ListingDetail, next: ListingDetail, what?: string): Banner {
  const passedBefore = new Map(before.checks.map((c) => [c.key, c.passed]));
  const fixed = next.checks.filter((c: CheckItem) => c.passed && !passedBefore.get(c.key)).map((c) => c.name);
  if (before.score !== next.score) {
    return { text: `Score ${percent(before.score)} → ${percent(next.score)}`, fixed, reason: null };
  }
  let reason: string;
  if (fixed.length > 0) {
    reason = "Score unchanged after rounding: the item passed, but it is worth too few points to move the score yet.";
  } else if ((what === "price" || what === "rate") && passedBefore.get("price_rule")) {
    reason = "Score unchanged: this listing already had a price, so another price does not change the score.";
  } else {
    reason = "Score unchanged: this change did not complete an item on the score list. See “How the score works”.";
  }
  return { text: `Score ${percent(next.score)} (unchanged)`, fixed, reason };
}


// One listing. Without a section it shows the dashboard; with one (for example Pricing) it shows only that section.
export function ListingPage({ id, section }: { id: number; section?: string }) {
  const [detail, setDetail] = useState<ListingDetail | null>(null);
  const detailRef = useRef<ListingDetail | null>(null);
  const [loadError, setLoadError] = useState("");
  const [status, setStatus] = useState<Status>(NO_SAVE_YET);
  const [banner, setBanner] = useState<Banner | null>(null);
  const [siblings, setSiblings] = useState<WorkspaceListing[]>([]);
  // Which long list is open in a pop-up window, if any.
  const [popup, setPopup] = useState<"missing" | "history" | null>(null);
  const [dropBusy, setDropBusy] = useState(false);
  const [dropError, setDropError] = useState("");
  const [dropSummary, setDropSummary] = useState<any | null>(null);
  const [dropId, setDropId] = useState<number | null>(null);
  const bannerTimer = useRef<number | undefined>(undefined);
  const pending = useRef(new Map<string, () => void>());


  const applyDetail = useCallback((next: ListingDetail) => {
    detailRef.current = next;
    setDetail(next);
    rememberListing({ id: next.id, name: next.name });
    api
      .get<WorkspaceListingsPage>(`/api/workspaces/${next.workspace_id}/listings?around=${next.id}&window=3`)
      .then((page) => setSiblings(page.items))
      .catch(() => undefined);
  }, []);

  const load = useCallback(() => {
    api
      .get<ListingDetail>(`/api/listings/${id}`)
      .then(applyDetail)
      .catch((problem: Error) => setLoadError(problem.message));
  }, [id, applyDetail]);

  useEffect(load, [load]);
  useEffect(() => () => window.clearTimeout(bannerTimer.current), []);

  const track: Track = useCallback((key, flush) => {
    if (flush) pending.current.set(key, flush);
    else pending.current.delete(key);
  }, []);

  const showBanner = (before: ListingDetail, next: ListingDetail, what?: string) => {
    setBanner(explain(before, next, what));
    window.clearTimeout(bannerTimer.current);
    bannerTimer.current = window.setTimeout(() => setBanner(null), 8000);
  };

  // Every change goes to the server. The page is then refreshed from the answer, so the missing
  // items, the checks and the score are always the saved ones.
  const send: Send = async (method, url, body, what) => {
    setStatus({ kind: "saving", text: "Saving…" });
    const before = detailRef.current;
    try {
      const next = await api.send<ListingDetail>(method, url, body);
      applyDetail(next);
      setStatus({ kind: "saved", text: `Saved at ${timeNow()}` });
      if (before) showBanner(before, next, what);
      return true;
    } catch (problem) {
      const reason = problem instanceof Error ? problem.message : "the change was refused";
      setStatus({ kind: "error", text: `Not saved: ${reason}` });
      return false;
    }
  };

  const saveAll = () => {
    const flushes = [...pending.current.values()];
    flushes.forEach((flush) => flush());
    if (flushes.length === 0) setStatus({ kind: "saved", text: `Saved at ${timeNow()}` });
  };

  if (loadError) return <p role="alert" className="text-danger">{loadError}</p>;
  if (!detail) return <p>Loading…</p>;

  const base = `/api/listings/${detail.id}`;
  const required = detail.required_missing;
  const nice = detail.missing.filter((item) => !required.includes(item));
  const canUndo = detail.history.some((entry) => !entry.undone);
  const policies = detail.rules.filter((rule) => rule.type === "policy");
  const prices = detail.rules.filter((rule) => rule.type === "pricing");
  const catalog = detail.amenity_catalog as CatalogItem[];
  const sectionDef = section ? SECTIONS.find((s) => s.id === section) : undefined;

  async function handleDrop(files: File[], text: string) {
    if (!detailRef.current) return;
    setDropBusy(true);
    setDropError("");
    try {
      const next = await dropOnListing(detailRef.current.id, files, text);
      setDropSummary(next.drop_summary ?? null);
      setDropId(next.drop_id ?? null);
      applyDetail(next);
      setStatus({ kind: "saved", text: `Saved at ${timeNow()}` });
    } catch (problem) {
      setDropError(problem instanceof Error ? problem.message : "The drop could not be read.");
    } finally {
      setDropBusy(false);
    }
  }

  async function undoDrop() {
    if (!dropId || !detailRef.current) return;
    setDropBusy(true);
    setDropError("");
    try {
      const next = await api.send<ListingDetail>("POST", `/api/listings/${detailRef.current.id}/drops/${dropId}/undo`);
      applyDetail(next);
      setDropSummary(null);
      setDropId(null);
      setStatus({ kind: "saved", text: `Saved at ${timeNow()}` });
    } catch (problem) {
      setDropError(problem instanceof Error ? problem.message : "The drop could not be undone.");
    } finally {
      setDropBusy(false);
    }
  }

  async function answerPhoto(addAsPhoto: boolean) {
    if (!detailRef.current || !dropId) return;
    setDropBusy(true);
    setDropError("");
    try {
      const next = await api.send<any>("POST", `/api/listings/${detailRef.current.id}/drops/${dropId}/photo`, { add_as_photo: addAsPhoto });
      applyDetail(next);
      setDropSummary(next.drop_summary ?? null);
    } catch (problem) {
      setDropError(problem instanceof Error ? problem.message : "The answer could not be saved.");
    } finally {
      setDropBusy(false);
    }
  }

  async function resolveChoice(choice: any, useTheirs: boolean) {
    if (!detailRef.current) return;
    setDropBusy(true);
    setDropError("");
    try {
      const next = await api.send<any>("POST", `/api/listings/${detailRef.current.id}/drops/choices`, { choice, use_theirs: useTheirs });
      applyDetail(next);
      setDropSummary((prev: any) => prev ? { ...prev, choices: (prev.choices || []).filter((c: any) => c.id !== choice.id) } : prev);
    } catch (problem) {
      setDropError(problem instanceof Error ? problem.message : "The choice could not be saved.");
    } finally {
      setDropBusy(false);
    }
  }

  // One trail at the top: business › listing › section. Each part is a link except the last.
  const crumbs: { label: string; href?: string }[] = [
    { label: detail.workspace_name, href: `#/workspace/${detail.workspace_id}` },
    { label: detail.name, href: `#/listing/${detail.id}` },
  ];
  if (sectionDef) crumbs.push({ label: sectionDef.title });
  // Back returns to the screen the user came from; a page opened directly goes to the dashboard.
  const goBack = () => {
    if (!confirmLeave()) return;
    if (window.history.length > 1) window.history.back();
    else window.location.hash = `#/listing/${detail.id}`;
  };

  const header = (
    <div className="page-header-band mb-4 flex flex-wrap items-start justify-between gap-4">
      <div className="min-w-0">
        <nav aria-label="Breadcrumb">
          <ol className="flex flex-wrap items-center gap-2 text-sm text-ink-2">
            {crumbs.map((crumb, index) => (
              <li key={crumb.label} className="flex items-center gap-2">
                {index > 0 && <span aria-hidden="true">›</span>}
                {crumb.href ? (
                  <a className="underline-offset-4 hover:text-ink hover:underline" href={crumb.href}>
                    {crumb.label}
                  </a>
                ) : (
                  <span aria-current="page" className="font-medium text-ink">
                    {crumb.label}
                  </span>
                )}
              </li>
            ))}
          </ol>
        </nav>
        <h2 className="mt-1 text-2xl font-semibold text-ink">{sectionDef ? sectionDef.title : detail.name}</h2>
      </div>
      <div className="flex flex-wrap items-center gap-3">
        {sectionDef && (
          <button type="button" className={buttonClass("secondary")} onClick={goBack}>
            Back
          </button>
        )}
        <button type="button" className={buttonClass("primary")} onClick={saveAll}>
          Save
        </button>
        <span aria-live="polite" className={status.kind === "error" ? "text-sm text-danger" : "text-sm text-muted"}>
          {status.text}
        </span>
      </div>
    </div>
  );

  const bannerView: ReactNode = banner && (
    <div className="text-sm text-ink-2" role="status">
      <div className="text-lg font-semibold">{banner.text}</div>
      {banner.fixed.map((item) => (
        <div key={item} className="text-success">
          ✓ Fixed: {item}
        </div>
      ))}
      {banner.reason && <div className="mt-1 text-warn">{banner.reason}</div>}
    </div>
  );

  const ownerCard = (
    <Card title="Owner contact" hint="How to reach the owner. Changes save as you type.">
      <OwnerForm
        email={detail.owner?.email ?? ""}
        phone={detail.owner?.phone ?? ""}
        onSave={(values) => void send("PATCH", `${base}/owner`, values)}
      />
    </Card>
  );

  if (section && !sectionDef) {
    return (
      <p>
        There is no section called “{section}”. <a href={`#/listing/${detail.id}`}>Back to dashboard</a>
      </p>
    );
  }

  if (sectionDef) {
    return (
      <SaveContext.Provider value={track}>
        {header}
        {bannerView && <div className="mb-4">{bannerView}</div>}
        <DropBox busy={dropBusy} error={dropError} summary={dropSummary} onDrop={handleDrop} onUndo={undoDrop} onChoice={resolveChoice} onPhoto={answerPhoto} />
        {sectionDef.id === "basics" && (
          <Card title="Basics" hint="The name, the type, and whether guests can book it.">
            <div className="grid gap-4 md:grid-cols-2">
              <TextField label="Listing name" value={detail.name} onSave={(value) => void send("PATCH", base, { name: value })} />
              <div>
                <SelectField
                  label="Type"
                  value={detail.listing_type ?? ""}
                  options={[{ value: "", label: "(none)" }, ...detail.types.map((t) => ({ value: t, label: t }))]}
                  onChange={(value) => value && void send("PATCH", base, { listing_type: value })}
                />
                {detail.type_guessed && <p className="text-xs text-muted">Guessed from the category “{detail.category}”.</p>}
              </div>
              <div>
                <SelectField
                  label="Guests can book it"
                  value={detail.is_bookable === null ? "" : String(detail.is_bookable)}
                  options={[
                    { value: "", label: "(not stated)" },
                    { value: "true", label: "yes" },
                    { value: "false", label: "no" },
                  ]}
                  onChange={(value) => value && void send("PATCH", base, { is_bookable: value === "true" })}
                />
                {detail.is_bookable_guessed && <p className="text-xs text-muted">Guessed from the type.</p>}
              </div>
            </div>
            <div className="mt-4">
              <LongTextField
                label="Description"
                value={detail.description ?? ""}
                onSave={(value) => void send("PATCH", base, { description: value })}
              />
            </div>
          </Card>
        )}
        {sectionDef.id === "photos" && (
          <Card title="Photos" hint="Only photos marked allowed for launch count towards the score and are exported. The cover goes first.">
            <PhotosCard photos={detail.photos} base={base} send={send} />
          </Card>
        )}
        {sectionDef.id === "pricing" && <CalendarPricingScreen detail={detail} base={base} send={send} />}
        {sectionDef.id === "rooms" && (
          <Card title="Spaces and amenities" hint="The places guests use: a villa, its bedrooms, a pool, a deck. Amenities are picked from the team's list, and their details are checked against it.">
            {detail.resources.length === 0 && <p className="text-sm text-muted">No places are linked to this listing yet.</p>}
            <ul className="space-y-4">
              {detail.resources.map((node) => (
                <RoomNode key={node.id} node={node} base={base} send={send} catalog={catalog} />
              ))}
            </ul>
            {detail.resources.length > 0 && (
              <div className="mt-4">
                <SpaceAdder base={base} send={send} buildings={detail.resources.map((b) => ({ id: b.id, name: b.name }))} buttonText="Add a space" />
              </div>
            )}
          </Card>
        )}
        {sectionDef.id === "locations" && (
          <Card title="Locations" hint="The business, each villa or car, and where guests go, on one map. Nothing is saved until you press Save location.">
            <LocationsCard locations={detail.locations} base={base} send={send} />
          </Card>
        )}
        {sectionDef.id === "policies" && (
          <Card title="Policies" hint="The terms that apply to this listing. A listing has exactly one cancellation policy.">
            {policies.length === 0 && <p className="mb-3 text-sm text-muted">No policies added yet.</p>}
            {policies.map((rule) => (
              <PolicyRow key={rule.link_id} rule={rule} base={base} send={send} />
            ))}
            <AddPolicy base={base} send={send} kinds={detail.policy_kinds} />
            <h4 className="mb-2 mt-6 font-medium text-ink">Add a price or policy that already exists</h4>
            <LinkRule base={base} send={send} others={detail.other_rules} />
          </Card>
        )}
        {sectionDef.id === "links" && (
          <Card
            title="Resources and links"
            hint="Every link from this listing: its rates and policies, photos, spaces and resources. A broken link points at something that is gone, or a photo with no address. Fix it in the section it belongs to."
          >
            {detail.links.length === 0 ? (
              <p className="text-sm text-muted">Nothing is linked to this listing yet.</p>
            ) : (
              <Table label="Links from this listing" testId="links-table">
                <thead>
                  <tr>
                    <Th>Type</Th>
                    <Th>Name</Th>
                    <Th>Status</Th>
                  </tr>
                </thead>
                <tbody>
                  {detail.links.map((link, index) => (
                    <tr key={`${link.kind}-${link.name}-${index}`} data-testid="link-row">
                      <Td>{link.kind}</Td>
                      <Td>{link.name}</Td>
                      <Td className="whitespace-normal">
                        {link.broken ? (
                          <span className="flex flex-wrap items-center gap-2">
                            <Tag tone="bad">Broken</Tag>
                            <span className="text-sm text-ink-2">{link.reason}</span>
                          </span>
                        ) : (
                          <Tag tone="good">OK</Tag>
                        )}
                      </Td>
                    </tr>
                  ))}
                </tbody>
              </Table>
            )}
          </Card>
        )}
        {sectionDef.id === "people" && (
          <>
            <Card title="Identities" hint="Everyone in this business with a role. An owner is needed before a listing is ready.">
              <PeopleCard
                workspaceId={detail.workspace_id}
                people={detail.people}
                history={detail.people_history}
                onChanged={load}
              />
            </Card>
            {ownerCard}
          </>
        )}
      </SaveContext.Provider>
    );
  }

  return (
    <SaveContext.Provider value={track}>
      {header}
      <DropBox busy={dropBusy} error={dropError} summary={dropSummary} onDrop={handleDrop} onUndo={undoDrop} onChoice={resolveChoice} onPhoto={answerPhoto} />
      <ListingDashboard detail={detail} siblings={siblings} banner={bannerView} />

      <div className="mt-4 grid items-start gap-4 lg:grid-cols-2">
        <div className={`flex items-center justify-between gap-4 p-4 ${GLASS}`}>
          <div>
            <p className="font-semibold text-ink">What is still missing, and how the score works</p>
            <p className="text-sm text-muted">
              {required.length + nice.length === 0 ? "Nothing is missing." : `${required.length + nice.length} items missing`}
            </p>
          </div>
          <button className={buttonClass("secondary")} aria-haspopup="dialog" onClick={() => setPopup("missing")}>
            Open
          </button>
        </div>
        <div className={`flex items-center justify-between gap-4 p-4 ${GLASS}`}>
          <div>
            <p className="font-semibold text-ink">History</p>
            <p className="text-sm text-muted">{detail.history.length === 0 ? "No changes yet." : `${detail.history.length} changes`}</p>
          </div>
          <button className={buttonClass("secondary")} aria-haspopup="dialog" onClick={() => setPopup("history")}>
            Open
          </button>
        </div>
      </div>

      <Modal
        open={popup === "missing"}
        title="What is still missing, and how the score works"
        onClose={() => setPopup(null)}
        testId="missing-popup"
      >
        {required.length + nice.length === 0 ? (
          <p className="text-ink-2">Nothing is missing.</p>
        ) : (
          <>
            <p className="text-sm font-medium text-ink-2">Required ({required.length})</p>
            <ul className="mb-3 list-disc pl-6 text-sm text-ink">
              {required.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
            {nice.length > 0 && (
              <>
                <p className="text-sm font-medium text-ink-2">Nice to have ({nice.length})</p>
                <ul className="list-disc pl-6 text-sm text-ink">
                  {nice.map((item) => (
                    <li key={item}>{item}</li>
                  ))}
                </ul>
              </>
            )}
          </>
        )}
        <div className="mt-4">
          <ScorePanel checks={detail.checks} score={detail.score} />
        </div>
      </Modal>

      <Modal open={popup === "history"} title="History" onClose={() => setPopup(null)} testId="history-popup">
        <button className={buttonClass("secondary")} disabled={!canUndo} onClick={() => void send("POST", `${base}/undo`)}>
          Undo last change
        </button>
        <ul className="mt-4 space-y-1 text-sm text-ink-2">
          {detail.history.map((entry) => (
            <li key={entry.id}>
              {when(entry.changed_utc)}: {entry.summary}
              {entry.undone ? " (undone)" : ""}
            </li>
          ))}
        </ul>
        {detail.people_history.length > 0 && (
          <>
            <h3 className="mt-6 text-sm font-medium text-ink">Identities in this business (undo them in the Identities section)</h3>
            <ul className="mt-2 space-y-1 text-sm text-ink-2">
              {detail.people_history.map((entry) => (
                <li key={entry.id}>
                  {when(entry.changed_utc)}: {entry.summary}
                  {entry.undone ? " (undone)" : ""}
                </li>
              ))}
            </ul>
          </>
        )}
      </Modal>
    </SaveContext.Provider>
  );
}

// The plain line that says what a policy is, for example "Cancellation: Flexible".
function policySummary(subtype: string | null, value: string | null, name: string): string {
  if (subtype === "cancellation" && value) return `Cancellation: ${value[0].toUpperCase()}${value.slice(1)}`;
  if (subtype === "damage" && value) return `Damage deposit: $${value}`;
  return KIND_LABELS[subtype ?? ""] ?? name;
}

function PolicyRow(props: { rule: ListingDetail["rules"][number]; base: string; send: Send }) {
  const { rule, base, send } = props;
  const [editing, setEditing] = useState(false);
  const subtype = rule.subtype ?? "";
  return (
    <div className="mb-3 rounded-sm border border-line p-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="text-sm text-ink">
          <span className="font-semibold">{policySummary(rule.subtype, rule.value, rule.name)}</span>
          {rule.description && <p className="text-muted">{rule.description}</p>}
        </div>
        <div className="flex gap-2">
          <button className={buttonClass("secondary")} onClick={() => setEditing(!editing)}>
            Edit
          </button>
          <button className={buttonClass("secondary")} onClick={() => void send("DELETE", `${base}/rule-links/${rule.link_id}`)}>
            Unlink
          </button>
        </div>
      </div>
      {editing && (
        <PolicyQuestions
          kind={subtype}
          initial={answersFromRule(subtype, rule.value, rule.description)}
          submitLabel="Save policy"
          onSubmit={(values: PolicyValues) => send("PATCH", `${base}/rules/${rule.id}`, values)}
          onCancel={() => setEditing(false)}
        />
      )}
    </div>
  );
}

function AddPolicy(props: { base: string; send: Send; kinds: string[] }) {
  const { base, send, kinds } = props;
  const [open, setOpen] = useState(false);
  if (!open) {
    return (
      <button className={`${buttonClass("primary")} mt-2`} onClick={() => setOpen(true)}>
        Add policy
      </button>
    );
  }
  return (
    <AddPolicyForm
      kinds={kinds}
      onSubmit={(kind, values) => send("POST", `${base}/policies`, { kind, ...values })}
      onCancel={() => setOpen(false)}
    />
  );
}

function LinkRule(props: { base: string; send: Send; others: ListingDetail["other_rules"] }) {
  const { base, send, others } = props;
  const [choice, setChoice] = useState("");
  return (
    <div className="flex items-center gap-3">
      <Select value={choice} onChange={(e) => setChoice(e.target.value)}>
        <option value="">(choose one)</option>
        {others.map((rule) => (
          <option key={rule.id} value={rule.id}>
            {rule.name} ({rule.type}
            {rule.subtype ? `, ${rule.subtype}` : ""})
          </option>
        ))}
      </Select>
      <button
        className={buttonClass("secondary")}
        disabled={choice === ""}
        onClick={async () => {
          if (await send("POST", `${base}/rule-links`, { rule_id: Number(choice) })) setChoice("");
        }}
      >
        Link rule
      </button>
    </div>
  );
}

function OwnerForm(props: { email: string; phone: string; onSave: (values: { email: string; phone: string }) => void }) {
  const { email: savedEmail, phone: savedPhone, onSave } = props;
  const [email, setEmail] = useState(savedEmail);
  const [phone, setPhone] = useState(savedPhone);
  const latest = useRef({ email, phone });
  latest.current = { email, phone };
  const auto = useAutosave(() => onSave(latest.current));
  useEffect(() => {
    if (auto.dirty.current) return;
    setEmail(savedEmail);
    setPhone(savedPhone);
  }, [savedEmail, savedPhone, auto.dirty]);
  const edit = (set: (value: string) => void) => (value: string) => {
    set(value);
    auto.schedule();
  };
  return (
    <div className="grid gap-4 md:grid-cols-2" onBlur={auto.flush}>
      <label className="block text-sm text-ink-2">
        <span className="mb-1 block">Email</span>
        <input className={`${INPUT_CLASS} w-full`} value={email} onChange={(e) => edit(setEmail)(e.target.value)} />
      </label>
      <label className="block text-sm text-ink-2">
        <span className="mb-1 block">Phone</span>
        <input className={`${INPUT_CLASS} w-full`} value={phone} onChange={(e) => edit(setPhone)(e.target.value)} />
      </label>
    </div>
  );
}

// One building or room, its amenities, and the rooms inside it.
function RoomNode(props: { node: Room; base: string; send: Send; catalog: CatalogItem[] }) {
  const { node, base, send, catalog } = props;
  return (
    <li className="rounded-sm border border-line p-4" data-room={node.name}>
      <div className="mb-2 flex items-center justify-between gap-3">
        <div>
          <span className="font-semibold text-ink">{node.name}</span>{" "}
          <span className="text-sm text-muted">{node.kind === "building" ? "Villa or building" : spaceTypeLabel(node.screen_type)}</span>
        </div>
        <button className={buttonClass("secondary")} onClick={() => void send("DELETE", `${base}/rooms/${node.id}`)}>
          Remove
        </button>
      </div>
      <TextField label="Space" value={node.name} onSave={(value) => void send("PATCH", `${base}/rooms/${node.id}`, { name: value })} />

      {node.kind === "space" && <SpaceAttributes base={base} node={node} send={send} />}

      <h4 className="mb-2 mt-4 text-sm font-medium text-ink">Amenities</h4>
      <ul className="space-y-3">
        {node.amenities.map((amenity) => (
          <AmenityRow key={amenity.id} amenity={amenity} base={base} send={send} catalog={catalog} />
        ))}
      </ul>
      <AddAmenity base={base} send={send} roomId={node.id} catalog={node.catalog} />
      {node.kind === "building" && node.rooms.length === 0 && <RoomsFromDescription base={base} node={node} send={send} />}

      <ul className="mt-4 space-y-4">
        {node.rooms.map((child) => (
          <RoomNode key={child.id} node={child} base={base} send={send} catalog={catalog} />
        ))}
      </ul>
      <div className="mt-4">
        <SpaceAdder base={base} send={send} buildingId={node.id} buttonText="Add a space inside this one" />
      </div>
    </li>
  );
}

function spaceTypeLabel(subkind: string | null): string {
  return SPACE_TYPES.find((t) => t.subkind === subkind)?.label ?? plainLabel(subkind ?? "");
}

// A space needs a type. Choosing the type fills in its default name, which the owner can change.
// Either inside a given building or, at the top, a choice of buildings.
function SpaceAdder(props: {
  base: string;
  send: Send;
  buttonText: string;
  buildingId?: number;
  buildings?: { id: number; name: string }[];
}) {
  const { base, send, buttonText, buildingId, buildings } = props;
  const [type, setType] = useState(SPACE_TYPES[0].subkind);
  const [name, setName] = useState(SPACE_TYPES[0].label);
  const [building, setBuilding] = useState<number | undefined>(buildingId ?? buildings?.[0]?.id);
  const choose = (subkind: string) => {
    setType(subkind);
    setName(SPACE_TYPES.find((t) => t.subkind === subkind)?.label ?? "");
  };
  return (
    <div className="flex flex-wrap items-end gap-3 rounded-sm bg-glass p-3" data-testid="space-adder">
      <SelectField label="Type" value={type} options={SPACE_TYPES.map((t) => ({ value: t.subkind, label: t.label }))} onChange={choose} />
      <label className="block text-sm text-ink-2">
        <span className="mb-1 block">Name</span>
        <input className={INPUT_CLASS} value={name} onChange={(e) => setName(e.target.value)} />
      </label>
      {buildings && buildings.length > 1 && (
        <SelectField
          label="In"
          value={String(building ?? "")}
          options={buildings.map((b) => ({ value: String(b.id), label: b.name }))}
          onChange={(value) => setBuilding(Number(value))}
        />
      )}
      <button
        className={buttonClass("secondary")}
        onClick={async () => {
          const target = buildingId ?? building;
          if (target === undefined) return;
          if (await send("POST", `${base}/rooms`, { building_id: target, name: name.trim() || SPACE_TYPES.find((t) => t.subkind === type)?.label, subkind: type }, "space")) {
            setName(SPACE_TYPES.find((t) => t.subkind === type)?.label ?? "");
          }
        }}
      >
        {buttonText}
      </button>
    </div>
  );
}

// One amenity already on a room: its name, quantity and details, with Edit and Remove.
function AmenityRow(props: { amenity: Room["amenities"][number]; base: string; send: Send; catalog: CatalogItem[] }) {
  const { amenity, base, send, catalog } = props;
  const [editing, setEditing] = useState(false);
  const item = catalog.find((c) => c.key === amenity.key);
  const quantity = item?.counted && amenity.quantity != null ? ` × ${amenity.quantity}` : "";
  const details = detailsSummary(amenity.details);
  return (
    <li className="rounded-sm bg-glass p-3">
      <div className="flex items-center justify-between gap-3">
        <div className="text-sm text-ink">
          <span className="font-medium">
            {item?.name ?? amenity.key}
            {quantity}
          </span>
          {details && <span className="text-muted"> — {details}</span>}
        </div>
        <div className="flex gap-2">
          <button className={buttonClass("secondary")} onClick={() => setEditing(!editing)}>
            Edit
          </button>
          <button className={buttonClass("secondary")} onClick={() => void send("DELETE", `${base}/amenities/${amenity.id}`)}>
            Remove
          </button>
        </div>
      </div>
      {editing && item && (
        <AmenityEditor
          item={item}
          quantity={amenity.quantity}
          details={amenity.details}
          onSave={(body) => void send("PATCH", `${base}/amenities/${amenity.id}`, body)}
          onDone={() => setEditing(false)}
        />
      )}
    </li>
  );
}

// Add an amenity: pick it from the team's list, then fill in only the details it allows.
function AddAmenity(props: { base: string; send: Send; roomId: number; catalog: CatalogItem[] }) {
  const { base, send, roomId, catalog } = props;
  const [chosen, setChosen] = useState(catalog[0]?.key ?? "");
  const [fields, setFields] = useState<Record<string, string>>({});
  const [custom, setCustom] = useState<CustomDetail[]>([]);
  const [quantity, setQuantity] = useState("");
  // Only amenities that fit this place are offered; if the chosen one does not, the first that fits is used.
  const key = catalog.some((c) => c.key === chosen) ? chosen : (catalog[0]?.key ?? "");
  const item = catalog.find((c) => c.key === key);
  return (
    <div className="mt-3 rounded-sm border border-dashed border-line p-3">
      <div className="flex flex-wrap items-end gap-4">
        <SelectField
          label="Add an amenity"
          value={key}
          options={catalog.map((c) => ({ value: c.key, label: c.name }))}
          onChange={(value) => {
            setChosen(value);
            setFields({});
            setCustom([]);
            setQuantity("");
          }}
        />
        {item?.counted && (
          <label className="block text-sm text-ink-2">
            <span className="mb-1 block">Quantity</span>
            <input className={INPUT_CLASS} inputMode="numeric" value={quantity} onChange={(e) => setQuantity(e.target.value)} />
          </label>
        )}
      </div>
      {item && (
        <div className="mt-3">
          <DetailFields spec={item.details} values={fields} onChange={(name, value) => setFields({ ...fields, [name]: value })} />
        </div>
      )}
      {item && <CustomDetailRows rows={custom} onChange={setCustom} />}
      <button
        className={`${buttonClass("primary")} mt-3`}
        disabled={!item}
        onClick={async () => {
          if (!item) return;
          const values = fieldsToDetails(item.details, fields);
          const rows = customToSend(custom);
          const ok = await send("POST", `${base}/rooms/${roomId}/amenities`, {
            key: item.key,
            quantity: item.counted ? quantity : null,
            details: rows.length > 0 ? { ...values, [CUSTOM_KEY]: rows } : values,
          });
          if (ok) {
            setFields({});
            setCustom([]);
            setQuantity("");
          }
        }}
      >
        Add amenity
      </button>
    </div>
  );
}


type DropPart = "filled" | "updated" | "choices" | "not_understood";

// Values from a drop are shown as people read them: prices are whole cents, shown as dollars.
function dropValue(field: string, value: unknown): string {
  if (field === "value_cents" && typeof value === "number") {
    const cents = Math.round(value);
    return `$${Math.floor(cents / 100)}.${String(cents % 100).padStart(2, "0")}`;
  }
  return String(value);
}

function DropBox({
  busy, error, summary, onDrop, onUndo, onChoice, onPhoto,
}: {
  busy: boolean;
  error: string;
  summary: any | null;
  onDrop: (files: File[], text: string) => Promise<void>;
  onUndo: () => Promise<void>;
  onChoice: (choice: any, useTheirs: boolean) => Promise<void>;
  onPhoto: (addAsPhoto: boolean) => Promise<void>;
}) {
  const [over, setOver] = useState(false);
  const [text, setText] = useState("");
  const [openPart, setOpenPart] = useState<DropPart | null>(null);
  const fileRef = useRef<HTMLInputElement | null>(null);

  async function submitFiles(files: FileList | File[]) {
    const list = Array.from(files);
    if (list.length === 0) return;
    await onDrop(list, "");
  }

  async function submitText() {
    if (!text.trim()) return;
    await onDrop([], text);
    setText("");
  }

  return (
    <Card title="Drop or paste anything" hint="Drop a PDF, image, or text. I’ll read it, fill what’s missing, and show you what I’m not sure about.">
      <div
        data-testid="drop-box"
        className={`rounded-2xl border border-dashed p-4 ${over ? "border-accent bg-accent/5" : "border-line bg-surface/40"}`}
        onDragOver={(e) => { e.preventDefault(); setOver(true); }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); void submitFiles(e.dataTransfer.files); }}
      >
        <div className="flex flex-wrap items-center gap-3">
          <button type="button" className={buttonClass("secondary")} onClick={() => fileRef.current?.click()} disabled={busy}>
            Choose file
          </button>
          <span className="text-sm text-muted">or drop a file here</span>
          <input ref={fileRef} type="file" className="hidden" multiple onChange={(e) => { if (e.target.files) void submitFiles(e.target.files); e.currentTarget.value = ""; }} />
          {busy && <span className="text-sm text-muted">Reading…</span>}
        </div>
        <div className="mt-3">
          <label className="block text-sm font-medium text-ink">Paste text</label>
          <textarea className={`${INPUT_CLASS} mt-1 min-h-24 w-full`} value={text} onChange={(e) => setText(e.target.value)} placeholder="Paste text from a message, email, or page" />
          <div className="mt-2">
            <button type="button" className={buttonClass("secondary")} onClick={() => void submitText()} disabled={busy || !text.trim()}>
              Read pasted text
            </button>
          </div>
        </div>
      </div>
      {error && <p className="mt-3 text-sm text-danger" role="alert">{error}</p>}
      {summary && (
        <div className="mt-4 space-y-3" data-testid="drop-summary">
          <div className="flex flex-wrap gap-2 text-sm">
            {([
              ["filled", "Filled", summary.filled?.length || 0],
              ["updated", "Updated", summary.updated?.length || 0],
              ["choices", "Need your choice", summary.choices?.length || 0],
              ["not_understood", "Not understood", summary.not_understood?.length || 0],
            ] as [DropPart, string, number][]).map(([part, label, count]) => (
              <button
                key={part}
                type="button"
                data-testid={`drop-count-${part}`}
                aria-expanded={openPart === part}
                className={buttonClass(openPart === part ? "primary" : "secondary")}
                onClick={() => setOpenPart(openPart === part ? null : part)}
              >
                {label}: {count}
              </button>
            ))}
          </div>
          {summary.files?.length > 0 && (
            <div className="text-sm text-muted">Files kept: {summary.files.map((f: any) => f.name).join(", ")}</div>
          )}
          {openPart === "filled" && (
            <ul className="text-sm text-ink-2 list-disc pl-5" data-testid="drop-list-filled">
              {(summary.filled || []).map((f: any, i: number) => <li key={i}>{f.label}: {dropValue(f.field, f.value)} <span className="text-muted">({f.file_name}, {f.source_kind})</span></li>)}
            </ul>
          )}
          {openPart === "updated" && (
            <ul className="text-sm text-ink-2 list-disc pl-5" data-testid="drop-list-updated">
              {(summary.updated || []).map((f: any, i: number) => <li key={i}>{f.label}: {dropValue(f.field, f.old)} → {dropValue(f.field, f.value)} <span className="text-muted">({f.file_name}, {f.source_kind})</span></li>)}
            </ul>
          )}
          {openPart === "choices" && (
            <div className="space-y-2" data-testid="drop-list-choices">
              {(summary.choices || []).map((c: any) => (
                <div key={c.id} className="rounded-xl border border-line p-3 text-sm">
                  <div className="font-medium text-ink">{c.label}</div>
                  <div className="text-muted">{c.file_name}: “{c.line}”</div>
                  <div className="mt-2 flex flex-wrap gap-2">
                    <button type="button" className={buttonClass("secondary")} disabled={busy} onClick={() => void onChoice(c, false)}>Keep mine ({dropValue(c.field, c.mine)})</button>
                    <button type="button" className={buttonClass("primary")} disabled={busy} onClick={() => void onChoice(c, true)}>Use this ({dropValue(c.field, c.theirs)})</button>
                  </div>
                </div>
              ))}
              {(summary.choices || []).length === 0 && <p className="text-sm text-muted">Nothing needs your choice.</p>}
            </div>
          )}
          {openPart === "not_understood" && (
            <ul className="text-sm text-ink-2 list-disc pl-5" data-testid="drop-list-not-understood">
              {(summary.not_understood || []).map((u: any, i: number) => <li key={i}>{u.line} <span className="text-muted">({u.file_name}{u.reason ? `: ${u.reason}` : ""})</span></li>)}
            </ul>
          )}
          {summary.photo_question && (
            <div className="rounded-xl border border-line p-3 text-sm" data-testid="drop-photo-question">
              <div className="text-ink">{summary.photo_question.message}</div>
              {summary.photo_question.answered ? (
                <div className="mt-2 text-muted">
                  {summary.photo_question.answered === "photo" ? "Added to the photos." : "Not added to the photos."}
                </div>
              ) : (
                <div className="mt-2 flex flex-wrap gap-2">
                  <button type="button" className={buttonClass("primary")} disabled={busy} onClick={() => void onPhoto(true)}>Yes, add it to the photos</button>
                  <button type="button" className={buttonClass("secondary")} disabled={busy} onClick={() => void onPhoto(false)}>No, not a photo</button>
                </div>
              )}
            </div>
          )}
          <div>
            <button type="button" className={buttonClass("secondary")} onClick={() => void onUndo()} disabled={busy}>Undo this drop</button>
          </div>
        </div>
      )}
    </Card>
  );
}

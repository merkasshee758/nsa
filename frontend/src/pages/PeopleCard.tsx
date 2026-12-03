import { useState } from "react";
import { api, ApiError } from "../api";
import { HistoryLine, Person } from "../types";
import { buttonClass, GLASS, INPUT_CLASS, Modal, Select } from "../ui";

export const ROLE_CHOICES = [
  { value: "owner", label: "Owner" },
  { value: "administrator", label: "Administrator" },
  { value: "manager", label: "Manager" },
  { value: "member", label: "Member" },
  { value: "viewer", label: "Viewer" },
];

// People in a workspace: name, email, phone and role. Each change is saved at once, goes into the
// workspace history, and can be undone with the button below the list.
export function PeopleCard(props: { workspaceId: number; people: Person[]; history: HistoryLine[]; onChanged: () => void }) {
  const { workspaceId, people, history, onChanged } = props;
  const [error, setError] = useState("");
  const base = `/api/workspaces/${workspaceId}/people`;
  const newest = history.find((entry) => !entry.undone);
  const [historyOpen, setHistoryOpen] = useState(false);
  const run = async (method: string, url: string, body?: unknown) => {
    try {
      await api.send(method, url, body);
      setError("");
      onChanged();
      return true;
    } catch (problem) {
      setError(problem instanceof ApiError || problem instanceof Error ? problem.message : "The change was refused");
      return false;
    }
  };
  const hasOwner = people.some((p) => p.role === "owner");

  return (
    <div>
      {!hasOwner && (
        <p className="mb-3 rounded-sm bg-warn-soft p-3 text-sm text-warn">
          This workspace has no owner yet. A listing needs an owner to be ready.
        </p>
      )}
      {error && (
        <p role="alert" className="mb-3 text-sm text-danger">
          {error}
        </p>
      )}
      {people.length === 0 && <p className="mb-3 text-sm text-muted">No people are listed yet.</p>}
      <ul className="space-y-3">
        {people.map((person) => (
          <PersonRow key={`${person.id}-${person.name}-${person.email}-${person.phone}-${person.role}`} person={person} base={base} run={run} />
        ))}
      </ul>
      <AddPerson base={base} run={run} />

      <div className={`mt-6 flex items-center justify-between gap-4 p-4 ${GLASS}`}>
        <div>
          <p className="font-semibold text-ink">Identity history</p>
          <p className="text-sm text-muted">{history.length === 0 ? "No changes to people yet." : `${history.length} changes`}</p>
        </div>
        <button className={buttonClass("secondary")} aria-haspopup="dialog" onClick={() => setHistoryOpen(true)}>
          Open
        </button>
      </div>
      <Modal open={historyOpen} title="Identity history" onClose={() => setHistoryOpen(false)} testId="identity-history-popup">
        <button
          className={buttonClass("secondary")}
          disabled={!newest}
          onClick={() => void run("POST", `${base}/undo`)}
        >
          Undo last change to people
        </button>
        {history.length === 0 && <p className="mt-4 text-sm text-muted">No changes to people yet.</p>}
        <ul className="mt-4 space-y-1 text-sm text-ink-2">
          {history.map((entry) => (
            <li key={entry.id}>
              {entry.summary}
              {entry.undone ? " (undone)" : ""}
            </li>
          ))}
        </ul>
      </Modal>
    </div>
  );
}

function PersonRow(props: { person: Person; base: string; run: (m: string, u: string, b?: unknown) => Promise<boolean> }) {
  const { person, base, run } = props;
  const [name, setName] = useState(person.name);
  const [email, setEmail] = useState(person.email);
  const [phone, setPhone] = useState(person.phone);
  const save = () => {
    if (name !== person.name || email !== person.email || phone !== person.phone) {
      void run("PATCH", `${base}/${person.id}`, { name, email, phone });
    }
  };
  return (
    <li data-testid="person" className="grid gap-3 rounded-sm border border-line p-3 md:layout-people md:items-end">
      <label className="block text-sm text-ink-2">
        <span className="mb-1 block">Name</span>
        <input className={`${INPUT_CLASS} w-full`} value={name} onChange={(e) => setName(e.target.value)} onBlur={save} />
      </label>
      <label className="block text-sm text-ink-2">
        <span className="mb-1 block">Email</span>
        <input className={`${INPUT_CLASS} w-full`} value={email} onChange={(e) => setEmail(e.target.value)} onBlur={save} />
      </label>
      <label className="block text-sm text-ink-2">
        <span className="mb-1 block">Phone</span>
        <input className={`${INPUT_CLASS} w-full`} value={phone} onChange={(e) => setPhone(e.target.value)} onBlur={save} />
      </label>
      <label className="block text-sm text-ink-2">
        <span className="mb-1 block">Role</span>
        <Select aria-label={`Role of ${person.name}`}
          value={person.role}
          onChange={(e) => void run("PATCH", `${base}/${person.id}`, { role: e.target.value })}
        >
          {ROLE_CHOICES.map((choice) => (
            <option key={choice.value} value={choice.value}>
              {choice.label}
            </option>
          ))}
        </Select>
      </label>
      <button className={buttonClass("secondary")} onClick={() => void run("DELETE", `${base}/${person.id}`)}>
        Remove
      </button>
    </li>
  );
}

function AddPerson(props: { base: string; run: (m: string, u: string, b?: unknown) => Promise<boolean> }) {
  const { base, run } = props;
  const [values, setValues] = useState({ name: "", email: "", phone: "", role: "member" });
  return (
    <div className="mt-4 grid gap-3 rounded-sm bg-glass p-4 md:layout-people md:items-end">
      <label className="block text-sm text-ink-2">
        <span className="mb-1 block">New person's name</span>
        <input className={`${INPUT_CLASS} w-full`} value={values.name} onChange={(e) => setValues({ ...values, name: e.target.value })} />
      </label>
      <label className="block text-sm text-ink-2">
        <span className="mb-1 block">Email</span>
        <input className={`${INPUT_CLASS} w-full`} value={values.email} onChange={(e) => setValues({ ...values, email: e.target.value })} />
      </label>
      <label className="block text-sm text-ink-2">
        <span className="mb-1 block">Phone</span>
        <input className={`${INPUT_CLASS} w-full`} value={values.phone} onChange={(e) => setValues({ ...values, phone: e.target.value })} />
      </label>
      <label className="block text-sm text-ink-2">
        <span className="mb-1 block">Role</span>
        <Select value={values.role} onChange={(e) => setValues({ ...values, role: e.target.value })}>
          {ROLE_CHOICES.map((choice) => (
            <option key={choice.value} value={choice.value}>
              {choice.label}
            </option>
          ))}
        </Select>
      </label>
      <button
        className={buttonClass("primary")}
        onClick={async () => {
          if (await run("POST", base, values)) setValues({ name: "", email: "", phone: "", role: "member" });
        }}
      >
        Add person
      </button>
    </div>
  );
}

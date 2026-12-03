import { useEffect, useState } from "react";
import { api } from "../api";
import { buttonClass, Card, INPUT_CLASS, PageHeader } from "../ui";
import { applyTheme, readTheme, THEME_CHOICES, ThemeChoice, writeTheme } from "../theme";

interface Source {
  id: number;
  domain: string;
}

// Settings. The approved photo sources: a photo link from one of these websites starts as allowed.
export function SettingsPage() {
  const [sources, setSources] = useState<Source[] | null>(null);
  const [domain, setDomain] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [theme, setTheme] = useState<ThemeChoice>(readTheme);

  const load = () =>
    api
      .get<Source[]>("/api/settings/photo-sources")
      .then(setSources)
      .catch((problem: Error) => setError(problem.message));

  useEffect(() => {
    void load();
  }, []);

  const change = async (method: string, url: string, body?: unknown, done?: string) => {
    try {
      setSources(await api.send<Source[]>(method, url, body));
      setError("");
      setMessage(done ?? "");
      return true;
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : "Not saved");
      return false;
    }
  };

  const pickTheme = (choice: ThemeChoice) => {
    setTheme(choice);
    writeTheme(choice);
    applyTheme(choice);
  };

  return (
    <section>
      <PageHeader title="Settings" text="Choices that apply to every business. Each one says what it does." />
      <Card title="Appearance" hint="Light or dark colours. This choice is kept in this browser only.">
        <div role="radiogroup" aria-label="Appearance" className="inline-flex flex-wrap gap-2">
          {THEME_CHOICES.map((choice) => (
            <button
              key={choice.value}
              type="button"
              role="radio"
              aria-checked={theme === choice.value}
              onClick={() => pickTheme(choice.value)}
              className={`rounded-pill border px-4 py-2 text-sm font-medium ${
                theme === choice.value ? "border-accent bg-accent-soft text-ink" : "border-glass-line bg-glass text-ink-2 hover:bg-glass-strong"
              }`}
            >
              {choice.label}
            </button>
          ))}
        </div>
      </Card>
      <Card
        title="Approved photo sources"
        hint="Website domains you trust, for example photos.example.com. A photo link from one of these starts as allowed. Every other link starts as not set. Airbnb links are never allowed."
      >
        {error && (
          <p role="alert" className="mb-3 text-sm text-danger">
            {error}
          </p>
        )}
        {sources && sources.length === 0 && <p className="mb-3 text-sm text-muted">The list is empty. No photo starts as allowed.</p>}
        <ul className="mb-4 space-y-2">
          {(sources ?? []).map((source) => (
            <li key={source.id} className="flex items-center justify-between rounded-sm border border-line px-3 py-2">
              <span className="font-mono text-sm text-ink">{source.domain}</span>
              <button
                className={buttonClass("secondary")}
                onClick={() => void change("DELETE", `/api/settings/photo-sources/${source.id}`, undefined, `Removed ${source.domain}.`)}
              >
                Remove
              </button>
            </li>
          ))}
        </ul>
        <div className="flex flex-wrap items-end gap-3">
          <label className="block text-sm text-ink-2">
            <span className="mb-1 block">Website domain</span>
            <input className={`${INPUT_CLASS} w-72`} placeholder="photos.example.com" value={domain} onChange={(e) => setDomain(e.target.value)} />
          </label>
          <button
            className={buttonClass("primary")}
            onClick={async () => {
              if (await change("POST", "/api/settings/photo-sources", { domain }, `Added ${domain.trim()}.`)) setDomain("");
            }}
          >
            Add source
          </button>
        </div>
        <p className="mt-3 rounded-sm bg-accent-soft p-3 text-sm text-ink-2">
          What this does: a photo link from a listed website starts as allowed when a listing is imported. Links from
          other websites start as not set, so someone checks them first.
        </p>
        {message && <p className="mt-3 text-sm text-success">{message}</p>}
      </Card>
    </section>
  );
}

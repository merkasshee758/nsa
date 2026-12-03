import { LogPage } from "./pages/LogPage";
import { useEffect, useState } from "react";
import { WorkspacesPage } from "./pages/WorkspacesPage";
import { WorkspacePage } from "./pages/WorkspacePage";
import { ListingPage } from "./pages/ListingPage";
import { ImportPage } from "./pages/ImportPage";
import { PriceCheckPage } from "./pages/PriceCheckPage";
import { lastListing } from "./memory";
import { SettingsPage } from "./pages/SettingsPage";
import { ThemeSwitch } from "./ThemeSwitch";
import { SeasonReview } from "./pages/SeasonReview";
import { StyleGuide } from "./pages/StyleGuide";

type Route =
  | { name: "workspaces" }
  | { name: "workspace"; id: number }
  | { name: "listing"; id: number; section?: string }
  | { name: "import" }
  | { name: "prices"; workspaceId: number | null }
  | { name: "log" }
  | { name: "settings" }
  | { name: "season-dates"; id: number }
  | { name: "style-guide" };

// Pages are addressed by the part of the web address after #, for example #/listing/12.
function parse(hash: string): Route {
  const parts = hash.replace(/^#\/?/, "").split("/");
  const id = Number(parts[1]);
  if (parts[0] === "workspace" && Number.isInteger(id)) return { name: "workspace", id };
  if (parts[0] === "listing" && Number.isInteger(id)) return { name: "listing", id, section: parts[2] || undefined };
  if (parts[0] === "settings") return { name: "settings" };
  if (parts[0] === "season-dates" && Number.isInteger(id)) return { name: "season-dates", id };
  if (parts[0] === "import") return { name: "import" };
  if (parts[0] === "style-guide") return { name: "style-guide" };
  if (parts[0] === "log") return { name: "log" };
  if (parts[0] === "prices") return { name: "prices", workspaceId: Number.isInteger(id) ? id : null };
  return { name: "workspaces" };
}

export function App() {
  const [route, setRoute] = useState<Route>(() => parse(window.location.hash));

  useEffect(() => {
    // On first open with no page chosen, go back to the listing that was open last.
    if (window.location.hash === "" || window.location.hash === "#/") {
      const last = lastListing();
      if (last) window.location.hash = `#/listing/${last.id}`;
    }
    const onChange = () => setRoute(parse(window.location.hash));
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);

  const current =
    route.name === "import"
      ? "import"
      : route.name === "prices"
        ? "prices"
        : route.name === "log"
          ? "log"
          : route.name === "settings"
            ? "settings"
            : route.name === "style-guide"
              ? "style-guide"
              : "workspaces";
  const link = (target: string, label: string, active: boolean) => (
    <a
      href={target}
      aria-current={active ? "page" : undefined}
      className={`block rounded-md px-4 py-3 text-sm ${
        active ? "bg-accent-soft font-semibold text-ink shadow-glass" : "text-muted hover:bg-glass"
      }`}
    >
      {label}
    </a>
  );
  return (
    <div className="flex h-screen overflow-hidden text-ink">
      <aside className="flex w-sidebar shrink-0 flex-col overflow-y-auto border-r border-glass-line bg-glass p-5 backdrop-blur">
        <div className="mb-8 flex items-center gap-3">
          <a href="#/" className="flex h-12 w-12 shrink-0 items-center justify-center rounded-md bg-logo-tile">
            <img
              src="/brand/nsa-emblem-sidebar-1x.png"
              srcSet="/brand/nsa-emblem-sidebar-1x.png 1x, /brand/nsa-emblem-sidebar-2x.png 2x"
              width={40}
              height={40}
              alt="NSA Task Force logo"
              className="h-10 w-10"
            />
          </a>
          <h1 className="text-xl font-bold text-ink">NSA Task Force</h1>
        </div>
        <nav className="space-y-1">
          {link("#/", "Workspaces", current === "workspaces")}
          {link("#/import", "Import", current === "import")}
          {link("#/prices", "Price check", current === "prices")}
          {link("#/log", "Activity log", current === "log")}
          {link("#/settings", "Settings", current === "settings")}
          {link("#/style-guide", "Style guide", current === "style-guide")}
        </nav>
        <div className="mt-auto space-y-3">
          <ThemeSwitch />
          <p className="text-xs text-muted">Listing enricher for Jouvae</p>
        </div>
      </aside>
      <main className="min-h-0 min-w-0 flex-1 overflow-y-auto p-8">
        {route.name === "workspaces" && <WorkspacesPage />}
        {route.name === "workspace" && <WorkspacePage id={route.id} />}
        {route.name === "listing" && <ListingPage key={route.id} id={route.id} section={route.section} />}
        {route.name === "import" && <ImportPage />}
        {route.name === "prices" && <PriceCheckPage workspaceId={route.workspaceId} />}
        {route.name === "log" && <LogPage />}
        {route.name === "settings" && <SettingsPage />}
        {route.name === "season-dates" && <SeasonReview workspaceId={route.id} />}
        {route.name === "style-guide" && <StyleGuide />}
      </main>
    </div>
  );
}

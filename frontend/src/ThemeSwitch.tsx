import { useEffect, useState } from "react";
import { applyTheme, writeTheme } from "./theme";

const isDarkNow = () => document.documentElement.classList.contains("dark");

const SUN = (
  <svg aria-hidden="true" viewBox="0 0 24 24" className="h-4 w-4 fill-none stroke-ink-2 stroke-2">
    <circle cx="12" cy="12" r="4" />
    <path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />
  </svg>
);

const MOON = (
  <svg aria-hidden="true" viewBox="0 0 24 24" className="h-4 w-4 fill-none stroke-ink-2 stroke-2">
    <path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z" />
  </svg>
);

// A small sun and moon switch for the sidebar. It sets the same saved choice as Settings.
export function ThemeSwitch() {
  const [dark, setDark] = useState(isDarkNow);

  // Follows the page, so it stays right when "Follow my computer" changes the mode by itself.
  useEffect(() => {
    const observer = new MutationObserver(() => setDark(isDarkNow()));
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });
    return () => observer.disconnect();
  }, []);

  const choose = (next: "light" | "dark") => {
    writeTheme(next);
    applyTheme(next);
    setDark(next === "dark");
  };

  const option = (value: "light" | "dark", label: string, icon: React.ReactNode) => {
    const active = dark === (value === "dark");
    return (
      <button
        type="button"
        aria-pressed={active}
        aria-label={label}
        title={label}
        onClick={() => choose(value)}
        className={`inline-flex h-8 w-8 items-center justify-center rounded-pill ${active ? "bg-accent-soft" : "hover:bg-glass"}`}
      >
        {icon}
      </button>
    );
  };

  return (
    <div role="group" aria-label="Appearance" className="inline-flex items-center gap-1 rounded-pill border border-glass-line bg-glass p-1">
      {option("light", "Light mode", SUN)}
      {option("dark", "Dark mode", MOON)}
    </div>
  );
}

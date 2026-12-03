// Light, dark, or follow the computer. The choice is remembered in this browser only.
export type ThemeChoice = "light" | "dark" | "system";

export const THEME_KEY = "nsa.theme";

export const THEME_CHOICES: { value: ThemeChoice; label: string }[] = [
  { value: "light", label: "Light" },
  { value: "dark", label: "Dark" },
  { value: "system", label: "Follow my computer" },
];

export function readTheme(): ThemeChoice {
  try {
    const saved = window.localStorage.getItem(THEME_KEY);
    return saved === "light" || saved === "dark" || saved === "system" ? saved : "system";
  } catch {
    return "system";
  }
}

export function writeTheme(choice: ThemeChoice): void {
  try {
    window.localStorage.setItem(THEME_KEY, choice);
  } catch {
    // Private browsing can refuse storage; the choice then lasts only for this visit.
  }
}

const dark = () => window.matchMedia("(prefers-color-scheme: dark)");

// Puts or takes away the "dark" class on the page. The colour tokens in index.css do the rest.
export function applyTheme(choice: ThemeChoice): void {
  const isDark = choice === "dark" || (choice === "system" && dark().matches);
  document.documentElement.classList.toggle("dark", isDark);
}

// Called once at start-up, and again when the computer changes between light and dark.
export function startTheme(): void {
  applyTheme(readTheme());
  dark().addEventListener("change", () => {
    if (readTheme() === "system") applyTheme("system");
  });
}

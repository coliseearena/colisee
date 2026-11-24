// Themes: light (default), dark, or custom (base light/dark + your accent colour).
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";

export type ThemeMode = "light" | "dark" | "custom";
export interface Theme {
  mode: ThemeMode;
  base: "light" | "dark"; // custom only
  accent: string; // custom only
}
const KEY = "colisee.theme";
const DEFAULT: Theme = { mode: "light", base: "light", accent: "#2563eb" };

function load(): Theme {
  try {
    return { ...DEFAULT, ...JSON.parse(localStorage.getItem(KEY) ?? "{}") };
  } catch {
    return DEFAULT;
  }
}

/** Readable text on top of an accent colour. */
function onColor(hex: string): string {
  const m = hex.replace("#", "").match(/.{2}/g);
  if (!m) return "#fff";
  const [r, g, b] = m.map((x) => parseInt(x, 16) / 255);
  return 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.6 ? "#111827" : "#ffffff";
}

export function applyTheme(t: Theme) {
  const root = document.documentElement;
  const base = t.mode === "custom" ? t.base : t.mode;
  root.dataset.theme = base;
  if (t.mode === "custom") {
    root.style.setProperty("--c-accent", t.accent);
    root.style.setProperty("--c-accent-fg", onColor(t.accent));
  } else {
    root.style.removeProperty("--c-accent");
    root.style.removeProperty("--c-accent-fg");
  }
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", base === "dark" ? "#0f1115" : "#f6f7f9");
}

const Ctx = createContext<{ theme: Theme; setTheme: (t: Theme) => void }>({ theme: DEFAULT, setTheme: () => {} });

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [theme, set] = useState<Theme>(load());
  useEffect(() => applyTheme(theme), [theme]);
  const setTheme = (t: Theme) => {
    localStorage.setItem(KEY, JSON.stringify(t));
    set(t);
  };
  return <Ctx.Provider value={{ theme, setTheme }}>{children}</Ctx.Provider>;
}

export function useTheme() {
  return useContext(Ctx);
}

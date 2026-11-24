import { useEffect, useRef, useState, type ReactNode } from "react";
import { getVersion } from "./api";
import { useLang, useT } from "./i18n";
import { useTheme, type ThemeMode } from "./theme";
import { Crest } from "./ui";

const NAV = [
  { hash: "#/", en: "Arena", fr: "Arène" },
  { hash: "#/classement", en: "Rankings", fr: "Classements" },
  { hash: "#/conseil", en: "Advice", fr: "Conseil" },
  { hash: "#/modeles", en: "Models", fr: "Modèles" },
];

function active(hash: string, current: string) {
  if (hash === "#/") return current === "#/" || current === "" || current.startsWith("#/combat") || current.startsWith("#/serie");
  return current.startsWith(hash);
}

export default function Layout({ children, wide = false }: { children: ReactNode; wide?: boolean }) {
  const t = useT();
  const [hash, setHash] = useState(location.hash || "#/");
  const [open, setOpen] = useState(false);
  const [demo, setDemo] = useState(false);
  useEffect(() => {
    const on = () => {
      setHash(location.hash || "#/");
      setOpen(false);
    };
    window.addEventListener("hashchange", on);
    getVersion().then((v) => setDemo(v.demo)).catch(() => {});
    return () => window.removeEventListener("hashchange", on);
  }, []);

  return (
    <div className="min-h-dvh [:fullscreen_&]:bg-bg">
      <header className="sticky top-0 z-30 border-b border-line bg-bg/85 backdrop-blur supports-[backdrop-filter]:bg-bg/70 [:fullscreen_&]:hidden">
        <div className={`mx-auto flex h-14 items-center gap-3 px-4 ${wide ? "max-w-7xl" : "max-w-6xl"}`}>
          <a href="#/" className="flex items-center gap-2 font-semibold tracking-tight">
            <Crest size={26} />
            <span className="text-[17px]">Colisée</span>
          </a>
          {demo && <span className="hidden rounded-md bg-gold/15 px-2 py-0.5 text-xs font-medium text-gold sm:inline">demo</span>}
          <nav className="ml-6 hidden items-center gap-1 md:flex" aria-label="Main">
            {NAV.map((n) => (
              <a
                key={n.hash}
                href={n.hash}
                aria-current={active(n.hash, hash) ? "page" : undefined}
                className={`rounded-md px-3 py-1.5 text-sm transition-colors ${active(n.hash, hash) ? "bg-surface2 font-medium text-fg" : "text-muted hover:text-fg"}`}
              >
                {t(n.en, n.fr)}
              </a>
            ))}
            <a href="/docs/" className="rounded-md px-3 py-1.5 text-sm text-muted hover:text-fg">
              Docs
            </a>
          </nav>
          <div className="ml-auto flex items-center gap-1">
            <LangToggle />
            <ThemeMenu />
            <button
              type="button"
              className="ml-1 grid size-9 place-content-center rounded-md text-muted hover:bg-surface2 hover:text-fg md:hidden"
              aria-label={t("Menu", "Menu")}
              aria-expanded={open}
              onClick={() => setOpen((o) => !o)}
            >
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
                {open ? <path d="M6 6l12 12M18 6L6 18" /> : <path d="M4 7h16M4 12h16M4 17h16" />}
              </svg>
            </button>
          </div>
        </div>
        {open && (
          <nav className="border-t border-line bg-bg px-4 py-2 md:hidden" aria-label="Main">
            {[...NAV, { hash: "/docs/", en: "Docs", fr: "Docs" }].map((n) => (
              <a
                key={n.hash}
                href={n.hash}
                className={`block rounded-md px-3 py-2.5 text-[15px] ${active(n.hash, hash) ? "bg-surface2 font-medium" : "text-muted"}`}
              >
                {t(n.en, n.fr)}
              </a>
            ))}
          </nav>
        )}
      </header>
      <main className={`mx-auto w-full px-4 pb-16 pt-6 sm:pt-8 ${wide ? "max-w-7xl" : "max-w-6xl"} [:fullscreen_&]:max-w-none [:fullscreen_&]:pt-4`}>
        {children}
      </main>
    </div>
  );
}

function LangToggle() {
  const { lang, setLang } = useLang();
  return (
    <div className="flex h-8 items-center rounded-lg border border-line p-0.5 text-xs font-medium" role="group" aria-label="Language">
      {(["en", "fr"] as const).map((l) => (
        <button
          key={l}
          type="button"
          onClick={() => setLang(l)}
          aria-pressed={lang === l}
          className={`h-full rounded-md px-2 uppercase ${lang === l ? "bg-surface2 text-fg" : "text-muted hover:text-fg"}`}
        >
          {l}
        </button>
      ))}
    </div>
  );
}

const SWATCHES = ["#2563eb", "#7c3aed", "#0d9488", "#16a34a", "#c2410c", "#db2777", "#475569"];

function ThemeMenu() {
  const t = useT();
  const { theme, setTheme } = useTheme();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const close = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);
  const modes: { id: ThemeMode; en: string; fr: string }[] = [
    { id: "light", en: "Light", fr: "Clair" },
    { id: "dark", en: "Dark", fr: "Sombre" },
    { id: "custom", en: "Custom", fr: "Personnalisé" },
  ];
  return (
    <div className="relative" ref={ref}>
      <button
        type="button"
        className="grid size-9 place-content-center rounded-md text-muted hover:bg-surface2 hover:text-fg"
        aria-label={t("Theme", "Thème")}
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
      >
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
          <circle cx="12" cy="12" r="9" />
          <path d="M12 3a9 9 0 000 18z" fill="currentColor" />
        </svg>
      </button>
      {open && (
        <div className="absolute right-0 top-11 z-40 w-64 rounded-xl border border-line bg-surface p-3 shadow-lg">
          <p className="mb-2 text-xs font-medium text-muted">{t("Theme", "Thème")}</p>
          <div className="grid grid-cols-3 gap-1 rounded-lg bg-surface2 p-1">
            {modes.map((m) => (
              <button
                key={m.id}
                type="button"
                onClick={() => setTheme({ ...theme, mode: m.id })}
                className={`rounded-md py-1.5 text-xs font-medium ${theme.mode === m.id ? "bg-surface text-fg shadow-sm" : "text-muted"}`}
              >
                {t(m.en, m.fr)}
              </button>
            ))}
          </div>
          {theme.mode === "custom" && (
            <div className="mt-3 flex flex-col gap-3">
              <div className="flex items-center justify-between text-xs">
                <span className="text-muted">{t("Background", "Fond")}</span>
                <div className="flex gap-1">
                  {(["light", "dark"] as const).map((b) => (
                    <button
                      key={b}
                      type="button"
                      onClick={() => setTheme({ ...theme, base: b })}
                      className={`rounded-md border px-2 py-1 ${theme.base === b ? "border-accent text-fg" : "border-line text-muted"}`}
                    >
                      {b === "light" ? t("Light", "Clair") : t("Dark", "Sombre")}
                    </button>
                  ))}
                </div>
              </div>
              <div>
                <span className="text-xs text-muted">{t("Accent colour", "Couleur d'accent")}</span>
                <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                  {SWATCHES.map((c) => (
                    <button
                      key={c}
                      type="button"
                      aria-label={c}
                      onClick={() => setTheme({ ...theme, accent: c })}
                      className={`size-6 rounded-full ring-offset-2 ring-offset-surface ${theme.accent === c ? "ring-2 ring-fg" : ""}`}
                      style={{ background: c }}
                    />
                  ))}
                  <input
                    type="color"
                    value={theme.accent}
                    onChange={(e) => setTheme({ ...theme, accent: e.target.value })}
                    className="size-6 cursor-pointer rounded-full border border-line bg-transparent p-0"
                    aria-label={t("Pick a colour", "Choisir une couleur")}
                  />
                </div>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

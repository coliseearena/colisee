// English first, French on demand. t("English", "Français") keeps both texts side by side.
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";

export type Lang = "en" | "fr";
const KEY = "colisee.lang";

export function currentLang(): Lang {
  return localStorage.getItem(KEY) === "fr" ? "fr" : "en";
}

const Ctx = createContext<{ lang: Lang; setLang: (l: Lang) => void }>({ lang: "en", setLang: () => {} });

export function LangProvider({ children }: { children: ReactNode }) {
  const [lang, set] = useState<Lang>(currentLang());
  useEffect(() => {
    document.documentElement.lang = lang;
  }, [lang]);
  const setLang = (l: Lang) => {
    localStorage.setItem(KEY, l);
    set(l);
  };
  return <Ctx.Provider value={{ lang, setLang }}>{children}</Ctx.Provider>;
}

export function useLang() {
  return useContext(Ctx);
}

/** const t = useT(); t("Start the fight", "Lancer le combat") */
export function useT() {
  const { lang } = useContext(Ctx);
  return (en: string, fr: string) => (lang === "fr" ? fr : en);
}

export function tr(en: string, fr: string): string {
  return currentLang() === "fr" ? fr : en;
}

/** Labels of stored identifiers (the database keeps French ids). */
export const CATEGORY: Record<string, [string, string]> = {
  general: ["General", "Général"],
  code: ["Code", "Code"],
  resume: ["Summaries", "Résumé"],
  francais: ["French", "Français"],
  outils: ["Tool calling", "Outils"],
};
export const STATUS: Record<string, [string, string]> = {
  en_attente: ["queued", "en attente"],
  en_cours: ["running", "en cours"],
  termine: ["done", "terminé"],
  annule: ["cancelled", "annulé"],
  erreur: ["error", "erreur"],
  interrompu: ["interrupted", "interrompu"],
};
export function lbl(table: Record<string, [string, string]>, key: string | null | undefined, lang: Lang): string {
  const pair = key ? table[key] : undefined;
  return pair ? pair[lang === "fr" ? 1 : 0] : (key ?? "—");
}

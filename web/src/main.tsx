import "@fontsource-variable/inter";
import "@fontsource-variable/jetbrains-mono";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import { LangProvider } from "./i18n";
import "./index.css";
import { applyTheme, ThemeProvider } from "./theme";

// Thème appliqué avant le premier rendu : pas de flash clair → sombre.
try {
  applyTheme({ mode: "light", base: "light", accent: "#2563eb", ...JSON.parse(localStorage.getItem("colisee.theme") ?? "{}") });
} catch {
  /* thème par défaut */
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <ThemeProvider>
      <LangProvider>
        <App />
      </LangProvider>
    </ThemeProvider>
  </StrictMode>,
);

import { useEffect, useState } from "react";
import { api, gb, getVersion, shortModel, type FightSummary, type ModelInfo, type PackRun, type PackSummary } from "./api";
import { CATEGORY, lbl, STATUS, useLang, useT } from "./i18n";
import { DEFAULTS, loadSettings, MAX_MODELS, saveSettings, toRequest, type FightSettings } from "./settings";
import { Badge, Button, Card, PageHeader, SectionTitle } from "./ui";

export default function Home({ go }: { go: (hash: string) => void }) {
  const t = useT();
  const { lang } = useLang();
  const [models, setModels] = useState<ModelInfo[] | null>(null);
  const [picked, setPicked] = useState<string[]>([]);
  const [prompt, setPrompt] = useState("");
  const [category, setCategory] = useState("code");
  const [settings, setSettings] = useState<FightSettings>(loadSettings());
  const [advanced, setAdvanced] = useState(false);
  const [recent, setRecent] = useState<FightSummary[]>([]);
  const [packs, setPacks] = useState<PackSummary[]>([]);
  const [runs, setRuns] = useState<PackRun[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [demo, setDemo] = useState(false);

  useEffect(() => {
    api.models().then((d) => setModels(d.models)).catch((e) => setError(String(e.message ?? e)));
    api.fights().then(setRecent).catch(() => {});
    api.packs().then((d) => setPacks(d.packs)).catch(() => {});
    api.packRuns().then(setRuns).catch(() => {});
    getVersion().then((v) => setDemo(v.demo)).catch(() => {});
  }, []);

  useEffect(() => {
    // Exemple d'épreuve dans la langue de l'interface, tant que l'utilisateur n'a rien écrit.
    setPrompt((p) =>
      !p || p.startsWith("Write a function") || p.startsWith("Écris une fonction")
        ? t(
            "Write a Python function is_palindrome(s) that ignores case and spaces. Code only.",
            "Écris une fonction Python est_palindrome(s) qui ignore la casse et les espaces. Code seul.",
          )
        : p,
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lang]);

  const update = (patch: Partial<FightSettings>) => {
    const next = { ...settings, ...patch };
    setSettings(next);
    saveSettings(next);
  };
  const toggle = (ref: string) =>
    setPicked((p) => (p.includes(ref) ? p.filter((x) => x !== ref) : p.length < MAX_MODELS ? [...p, ref] : p));

  async function launch() {
    setBusy(true);
    setError(null);
    try {
      const { id } = await api.create({ models: picked, prompt, category, ...toRequest(settings) });
      go(`#/combat/${id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  }

  async function launchPack(id: string) {
    setBusy(true);
    setError(null);
    try {
      const r = await api.runPack(id, picked);
      go(`#/serie/${r.id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  }

  const sortedPacks = [...packs].sort((a, b) => Number(b.lang === lang) - Number(a.lang === lang) || a.titre.localeCompare(b.titre));

  return (
    <div className="flex flex-col gap-8">
      <PageHeader
        title={t("The arena for local models", "L'arène des modèles locaux")}
        subtitle={t(
          "Pick 2 to 6 models, give them a task, watch them race on your machine — then vote blind, or let Colisée pick the winner.",
          "Choisis 2 à 6 modèles, donne-leur une épreuve, regarde-les courir sur ta machine — puis vote à l'aveugle, ou laisse Colisée désigner le gagnant.",
        )}
      />

      {demo && (
        <Card className="border-gold/40 bg-gold/5 p-5">
          <p className="font-semibold text-gold">{t("Demo mode", "Mode démo")}</p>
          <p className="mt-1 text-sm text-muted">
            {t(
              "Real fights recorded on a Ryzen 7 6800H (32 GB, no dedicated GPU). Replay the races, vote blind, open Advice and download a card. To race your own models, run Colisée next to Ollama: ",
              "De vrais combats enregistrés sur un Ryzen 7 6800H (32 Go, sans GPU dédié). Rejoue les courses, vote à l'aveugle, ouvre le Conseil et télécharge une carte. Pour faire combattre tes modèles, lance Colisée à côté d'Ollama : ",
            )}
            <code className="font-mono text-fg">docker run --network host colisee</code>
          </p>
        </Card>
      )}

      {!demo && (
        <Card className="p-4 sm:p-6">
          <SectionTitle
            action={
              <span className="text-sm text-muted tabular">
                {picked.length}/{MAX_MODELS} {t("selected", "choisis")}
              </span>
            }
          >
            {t("New fight", "Nouveau combat")}
          </SectionTitle>

          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {models?.map((m) => {
              const i = picked.indexOf(m.ref);
              const on = i >= 0;
              return (
                <button
                  key={m.ref}
                  type="button"
                  onClick={() => toggle(m.ref)}
                  aria-pressed={on}
                  className={`flex items-center gap-3 rounded-lg border px-3 py-2.5 text-left transition-colors ${
                    on ? "border-accent bg-accent/5 ring-1 ring-accent" : "border-line hover:border-muted/60 hover:bg-surface2"
                  }`}
                >
                  <span
                    className={`grid size-7 shrink-0 place-content-center rounded-md font-mono text-xs font-semibold ${
                      on ? "bg-accent text-accent-fg" : "bg-surface2 text-muted"
                    }`}
                  >
                    {on ? "ABCDEF"[i] : "+"}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm font-medium">{m.name}</span>
                    <span className="block truncate font-mono text-[11px] text-muted">
                      {[m.parameter_size, m.quantization, gb(m.size_bytes)].filter(Boolean).join(" · ")}
                    </span>
                  </span>
                </button>
              );
            })}
            {models && models.length === 0 && (
              <p className="text-sm text-muted sm:col-span-2">
                {t("No model found. ", "Aucun modèle trouvé. ")}
                <a href="#/modeles" className="text-accent hover:underline">
                  {t("Download one →", "En télécharger un →")}
                </a>
              </p>
            )}
            {!models && !error && <p className="text-sm text-muted">{t("Looking for models…", "Recherche des modèles…")}</p>}
          </div>

          <label className="mt-5 flex flex-col gap-1.5">
            <span className="text-sm font-medium">{t("Task", "Épreuve")}</span>
            <textarea
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              rows={3}
              className="rounded-lg border border-line bg-bg p-3 font-mono text-sm outline-none focus:border-accent focus:ring-2 focus:ring-accent/20"
            />
          </label>

          <div className="mt-4 flex flex-wrap items-end gap-3">
            <label className="flex flex-col gap-1.5">
              <span className="text-sm font-medium">{t("Category", "Catégorie")}</span>
              <select
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                className="h-10 rounded-lg border border-line bg-surface px-3 text-sm"
              >
                {Object.keys(CATEGORY).map((c) => (
                  <option key={c} value={c}>
                    {lbl(CATEGORY, c, lang)}
                  </option>
                ))}
              </select>
            </label>
            <Button variant="ghost" onClick={() => setAdvanced((a) => !a)} aria-expanded={advanced}>
              {t("Advanced settings", "Réglages avancés")} {advanced ? "▴" : "▾"}
            </Button>
            <Button
              variant="primary"
              className="ml-auto w-full sm:w-auto"
              disabled={picked.length < 2 || !prompt.trim() || busy}
              onClick={launch}
            >
              {t("Start the fight", "Lancer le combat")}
            </Button>
          </div>

          {advanced && <Advanced s={settings} update={update} />}
          {!advanced && (
            <p className="mt-3 text-xs text-muted">
              {t("Same settings for every model", "Mêmes réglages pour tous")} · {t("temperature", "température")} {settings.temperature} · seed{" "}
              {settings.seed} · {settings.max_tokens} tokens max{settings.noThink ? t(" · no reasoning", " · sans réflexion") : ""}
            </p>
          )}
          {error && <p className="mt-3 text-sm text-bad">{error}</p>}
        </Card>
      )}

      <section>
        <SectionTitle>{t("Test packs", "Packs d'épreuves")}</SectionTitle>
        <p className="-mt-1 mb-3 text-sm text-muted">
          {t(
            "Ready-made task series, graded automatically (unit tests, JSON schema, criteria) — no model judges another.",
            "Des séries d'épreuves notées automatiquement (tests unitaires, schéma JSON, critères) — aucun modèle n'en juge un autre.",
          )}
        </p>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {sortedPacks.map((p) => (
            <Card key={p.id} className="flex flex-col gap-2 p-4">
              <div className="flex items-start justify-between gap-2">
                <h3 className="font-semibold">{p.titre}</h3>
                <Badge>{p.lang.toUpperCase()}</Badge>
              </div>
              <p className="flex-1 text-sm text-muted">{p.description}</p>
              <p className="font-mono text-[11px] text-muted">
                {p.epreuves} {t("tasks", "épreuves")} · {p.juges.join(", ")}
              </p>
              {!demo && (
                <Button
                  size="sm"
                  disabled={picked.length < 2 || busy}
                  onClick={() => launchPack(p.id)}
                  title={picked.length < 2 ? t("Pick 2 to 6 models above first", "Choisis d'abord 2 à 6 modèles ci-dessus") : ""}
                >
                  {picked.length >= 2 ? t(`Run with ${picked.length} models`, `Lancer avec ${picked.length} modèles`) : t("Pick models first", "Choisis des modèles")}
                </Button>
              )}
            </Card>
          ))}
        </div>
      </section>

      <div className="grid gap-8 lg:grid-cols-2">
        {runs.length > 0 && (
          <section>
            <SectionTitle>{t("Latest pack runs", "Dernières séries")}</SectionTitle>
            <Card className="divide-y divide-line">
              {runs.slice(0, 6).map((r) => (
                <a key={r.id} href={`#/serie/${r.id}`} className="flex flex-col gap-0.5 px-4 py-3 hover:bg-surface2">
                  <span className="flex items-center justify-between gap-2">
                    <span className="font-medium">{r.titre}</span>
                    <span className="font-mono text-xs text-muted tabular">
                      {r.done}/{r.total}
                    </span>
                  </span>
                  <span className="truncate font-mono text-xs text-muted">{r.models.map(shortModel).join(" · ")}</span>
                </a>
              ))}
            </Card>
          </section>
        )}
        {recent.length > 0 && (
          <section>
            <SectionTitle>{t("Latest fights", "Derniers combats")}</SectionTitle>
            <Card className="divide-y divide-line">
              {recent.slice(0, 8).map((f) => (
                <a key={f.id} href={`#/combat/${f.id}`} className="flex flex-col gap-1 px-4 py-3 hover:bg-surface2">
                  <span className="flex items-center gap-2">
                    <span className="min-w-0 flex-1 truncate text-sm">{f.prompt}</span>
                    {f.status === "termine" && !f.vote ? (
                      <Badge tone="gold">{t("to vote", "à voter")}</Badge>
                    ) : (
                      <span className="text-xs text-muted">{lbl(STATUS, f.status, lang)}</span>
                    )}
                  </span>
                  <span className="truncate font-mono text-xs text-muted">
                    {f.vote ? f.models.replaceAll("ollama/", "") : t(`${f.models.split(" · ").length} hidden contenders`, `${f.models.split(" · ").length} combattants masqués`)}
                  </span>
                </a>
              ))}
            </Card>
          </section>
        )}
      </div>
    </div>
  );
}

function Num(p: {
  label: string;
  hint?: string;
  value: number | null;
  onChange: (v: number | null) => void;
  step?: number;
  min?: number;
  max?: number;
  placeholder?: string;
}) {
  return (
    <label className="flex flex-col gap-1">
      <span className="text-xs font-medium">{p.label}</span>
      <input
        type="number"
        inputMode="decimal"
        step={p.step ?? 1}
        min={p.min}
        max={p.max}
        value={p.value ?? ""}
        placeholder={p.placeholder ?? "auto"}
        onChange={(e) => p.onChange(e.target.value === "" ? null : Number(e.target.value))}
        className="h-9 rounded-lg border border-line bg-bg px-2.5 font-mono text-sm outline-none focus:border-accent"
      />
      {p.hint && <span className="text-[11px] text-muted">{p.hint}</span>}
    </label>
  );
}

function Advanced({ s, update }: { s: FightSettings; update: (p: Partial<FightSettings>) => void }) {
  const t = useT();
  return (
    <div className="mt-4 rounded-lg border border-line bg-surface2/50 p-4">
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        <Num label={t("Temperature", "Température")} hint="0 – 2" step={0.1} min={0} max={2} value={s.temperature} onChange={(v) => update({ temperature: v ?? 0 })} />
        <Num label="Seed" hint={t("same seed = same answers", "même seed = mêmes réponses")} value={s.seed} onChange={(v) => update({ seed: v ?? 42 })} />
        <Num label={t("Max tokens", "Tokens max")} min={16} max={32768} value={s.max_tokens} onChange={(v) => update({ max_tokens: v ?? 400 })} />
        <Num label={t("Context size", "Taille du contexte")} hint="Ollama num_ctx" min={256} step={256} value={s.num_ctx} onChange={(v) => update({ num_ctx: v })} />
        <Num label="Top-k" min={0} value={s.top_k} onChange={(v) => update({ top_k: v })} />
        <Num label="Top-p" step={0.05} min={0} max={1} value={s.top_p} onChange={(v) => update({ top_p: v })} />
        <Num label={t("Repeat penalty", "Pénalité de répétition")} step={0.05} min={0} max={3} value={s.repeat_penalty} onChange={(v) => update({ repeat_penalty: v })} />
        <label className="flex flex-col gap-1">
          <span className="text-xs font-medium">Mode</span>
          <select
            value={s.mode}
            onChange={(e) => update({ mode: e.target.value as FightSettings["mode"] })}
            className="h-9 rounded-lg border border-line bg-bg px-2 text-sm"
          >
            <option value="auto">auto</option>
            <option value="relay">{t("relay (one by one)", "relais (un par un)")}</option>
            <option value="parallel">{t("parallel", "parallèle")}</option>
          </select>
          <span className="text-[11px] text-muted">{t("auto: relay without a dedicated GPU", "auto : relais sans GPU dédié")}</span>
        </label>
      </div>
      <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={s.noThink} onChange={(e) => update({ noThink: e.target.checked })} className="size-4 accent-[var(--c-accent)]" />
          {t("Disable reasoning (thinking models)", "Désactiver la réflexion (modèles qui pensent)")}
        </label>
        <Button size="sm" variant="ghost" onClick={() => update(DEFAULTS)}>
          {t("Reset to defaults", "Valeurs par défaut")}
        </Button>
      </div>
      <p className="mt-2 text-xs text-muted">
        {t("Empty = the engine's default. Saved for your next fights.", "Vide = valeur par défaut du moteur. Mémorisé pour tes prochains combats.")}
      </p>
    </div>
  );
}

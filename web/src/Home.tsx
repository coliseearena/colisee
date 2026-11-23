import { useEffect, useState } from "react";
import { api, CATEGORIES, gb, getVersion, shortModel, type FightSummary, type ModelInfo, type PackRun, type PackSummary } from "./api";

const STATUS: Record<string, string> = {
  termine: "terminé",
  en_cours: "en cours",
  en_attente: "en attente",
  annule: "annulé",
  erreur: "erreur",
  interrompu: "interrompu",
};

export default function Home({ go }: { go: (hash: string) => void }) {
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [picked, setPicked] = useState<string[]>([]);
  const [prompt, setPrompt] = useState(
    "Écris une fonction Python est_palindrome(s) qui ignore la casse et les espaces. Code seul.",
  );
  const [noThink, setNoThink] = useState(true);
  const [maxTokens, setMaxTokens] = useState(300);
  const [category, setCategory] = useState("code");
  const [recent, setRecent] = useState<FightSummary[]>([]);
  const [packs, setPacks] = useState<PackSummary[]>([]);
  const [runs, setRuns] = useState<PackRun[]>([]);
  const [demo, setDemo] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.models().then((d) => setModels(d.models)).catch((e) => setError(String(e.message ?? e)));
    api.fights().then(setRecent).catch(() => {});
    api.packs().then((d) => setPacks(d.packs)).catch(() => {});
    api.packRuns().then(setRuns).catch(() => {});
    getVersion().then((v) => setDemo(v.demo)).catch(() => {});
  }, []);

  const toggle = (ref: string) =>
    setPicked((p) => (p.includes(ref) ? p.filter((x) => x !== ref) : p.length < 4 ? [...p, ref] : p));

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

  async function launch() {
    setBusy(true);
    setError(null);
    try {
      const { id } = await api.create({
        models: picked,
        prompt,
        max_tokens: maxTokens,
        think: noThink ? false : null,
        category,
      });
      go(`#/combat/${id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-5xl px-5 py-8 flex flex-col gap-8">
      <header className="flex items-center gap-4">
        <Crest />
        <div className="flex-1">
          <h1 className="text-5xl font-black tracking-tight">Colisée</h1>
          <p className="text-brique text-lg font-semibold">L'arène des modèles locaux</p>
        </div>
        <a href="#/conseil" className="rounded-md bg-or px-4 py-2 font-semibold text-fond hover:opacity-90">
          Conseil
        </a>
        <a href="#/classement" className="rounded-md border border-or px-4 py-2 font-semibold text-or hover:bg-or/10">
          Classement
        </a>
      </header>

      {demo && (
        <section className="rounded-lg border border-or bg-or/10 p-5">
          <p className="font-semibold text-or">Mode démo</p>
          <p className="mt-1 text-sm">
            Combats réellement enregistrés sur un Ryzen 7 6800H (32 Go, sans GPU dédié) avec quatre modèles locaux. Rejoue les courses,
            vote à l'aveugle, ouvre le Conseil et télécharge une carte. Pour faire combattre tes propres modèles, installe Colisée à côté
            d'Ollama : <code className="font-mono">docker run --network host colisee</code>.
          </p>
        </section>
      )}

      <section className={`rounded-lg border border-ligne bg-carte p-5 flex flex-col gap-5 ${demo ? "hidden" : ""}`}>
        <h2 className="font-mono text-xs uppercase tracking-widest text-sourd">Nouveau combat</h2>
        <div>
          <p className="mb-2 text-sm text-sourd">Combattants : 2 à 4 ({picked.length}/4)</p>
          <div className="grid gap-2 sm:grid-cols-2">
            {models.map((m) => {
              const on = picked.includes(m.ref);
              const slot = on ? "ABCD"[picked.indexOf(m.ref)] : null;
              return (
                <button
                  key={m.ref}
                  type="button"
                  onClick={() => toggle(m.ref)}
                  aria-pressed={on}
                  className={`flex items-center gap-3 rounded-md border px-3 py-2 text-left transition ${
                    on ? "border-brique bg-brique/10" : "border-ligne hover:border-sourd"
                  }`}
                >
                  <span
                    className={`grid size-7 place-content-center rounded font-mono text-sm ${
                      on ? "bg-brique text-carte" : "border border-ligne text-sourd"
                    }`}
                  >
                    {slot ?? "+"}
                  </span>
                  <span className="flex-1 min-w-0">
                    <span className="block truncate font-semibold">{m.name}</span>
                    <span className="block font-mono text-xs text-sourd">
                      {m.backend} · {[m.parameter_size, m.quantization].filter(Boolean).join(" ")}{" "}
                      · {gb(m.size_bytes)}
                    </span>
                  </span>
                </button>
              );
            })}
            {!models.length && !error && <p className="text-sourd">Recherche des modèles…</p>}
          </div>
        </div>
        <label className="flex flex-col gap-2">
          <span className="text-sm text-sourd">L'épreuve</span>
          <textarea
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            rows={3}
            className="rounded-md border border-ligne bg-fond p-3 font-mono text-sm"
          />
        </label>
        <div className="flex flex-wrap items-center gap-5 text-sm">
          <label className="flex items-center gap-2">
            Catégorie
            <select
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              className="rounded border border-ligne bg-fond px-2 py-1"
            >
              {CATEGORIES.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.label}
                </option>
              ))}
            </select>
          </label>
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={noThink} onChange={(e) => setNoThink(e.target.checked)} />
            Sans réflexion
          </label>
          <label className="flex items-center gap-2">
            Tokens max
            <input
              type="number"
              min={16}
              max={4096}
              value={maxTokens}
              onChange={(e) => setMaxTokens(Number(e.target.value))}
              className="w-20 rounded border border-ligne bg-fond px-2 py-1 font-mono"
            />
          </label>
          <span className="text-sourd">Température 0 · seed 42 · mêmes réglages pour tous</span>
          <button
            type="button"
            disabled={picked.length < 2 || !prompt.trim() || busy}
            onClick={launch}
            className="ml-auto rounded-md bg-brique px-5 py-2.5 font-bold text-carte disabled:opacity-40"
          >
            Lancer le combat
          </button>
        </div>
        {error && <p className="text-sm text-red-400">{error}</p>}
      </section>

      <section className={`flex flex-col gap-3 ${demo ? "hidden" : ""}`}>
        <h2 className="font-mono text-xs uppercase tracking-widest text-sourd">
          Packs d'épreuves — notés automatiquement, sans modèle juge
        </h2>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {packs.map((p) => (
            <div key={p.id} className="flex flex-col gap-2 rounded-lg border border-ligne bg-carte p-4">
              <div className="flex items-baseline justify-between gap-2">
                <h3 className="font-bold">{p.titre}</h3>
                <span className="font-mono text-xs text-sourd">{p.epreuves} épreuves</span>
              </div>
              <p className="flex-1 text-sm text-sourd">{p.description}</p>
              <p className="font-mono text-xs text-sourd">juge : {p.juges.join(", ")}</p>
              <button
                type="button"
                disabled={picked.length < 2 || busy}
                onClick={() => launchPack(p.id)}
                title={picked.length < 2 ? "Choisis d'abord 2 à 4 combattants ci-dessus" : ""}
                className="rounded-md border border-brique px-3 py-1.5 text-sm font-semibold text-brique hover:bg-brique/10 disabled:opacity-40"
              >
                Lancer avec {picked.length >= 2 ? `${picked.length} modèles` : "les combattants choisis"}
              </button>
            </div>
          ))}
        </div>
        {runs.length > 0 && (
          <div className="flex flex-col gap-2">
            {runs.slice(0, 5).map((r) => (
              <a key={r.id} href={`#/serie/${r.id}`} className="flex flex-wrap items-baseline gap-x-4 rounded-md border border-ligne bg-carte px-4 py-2 hover:border-sourd">
                <span className="font-semibold">{r.titre}</span>
                <span className="font-mono text-xs text-sourd">
                  {r.done}/{r.total} épreuves · {r.models.map(shortModel).join(" · ")}
                </span>
              </a>
            ))}
          </div>
        )}
      </section>

      {recent.length > 0 && (
        <section className="flex flex-col gap-2">
          <h2 className="font-mono text-xs uppercase tracking-widest text-sourd">Derniers combats</h2>
          {recent.map((f) => (
            <a
              key={f.id}
              href={`#/combat/${f.id}`}
              className="flex flex-wrap items-baseline gap-x-4 gap-y-1 rounded-md border border-ligne bg-carte px-4 py-3 hover:border-sourd"
            >
              <span className="font-mono text-xs text-sourd">{STATUS[f.status] ?? f.status}</span>
              {f.status === "termine" && !f.vote && (
                <span className="rounded bg-or/15 px-2 py-0.5 font-mono text-xs text-or">à voter</span>
              )}
              <span className="flex-1 min-w-0 truncate">{f.prompt}</span>
              <span className="w-full truncate font-mono text-xs text-sourd">
                {f.vote ? f.models.replaceAll("ollama/", "") : `${f.models.split(" · ").length} combattants masqués`}
              </span>
            </a>
          ))}
        </section>
      )}
    </div>
  );
}

export function Crest({ size = 56 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" aria-hidden="true">
      <rect width="64" height="64" rx="12" fill="var(--color-brique)" />
      <path d="M10 46h44v6H10z" fill="var(--color-carte)" />
      <g fill="var(--color-carte)">
        <path d="M12 24h40v4H12z" />
        <path d="M14 28h6v18h-6zM25 28h6v18h-6zM36 28h6v18h-6zM47 28h4v18h-4z" opacity=".9" />
      </g>
      <path d="M20 12c4 6 20 6 24 0" fill="none" stroke="var(--color-or)" strokeWidth="3" strokeLinecap="round" />
    </svg>
  );
}

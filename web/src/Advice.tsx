import { useEffect, useState } from "react";
import { getVersion, shortModel } from "./api";

interface Verdict {
  usage: string;
  label: string;
  keep: string | null;
  source: "packs" | "votes" | "vitesse" | null;
  why: string;
  fast: { model: string; score: number; tok_s: number; speedup: number } | null;
}
interface ModelRow {
  ref: string;
  params_b: number | null;
  active_b: number | null;
  quant: string | null;
  size_gb: number | null;
  size_source: string;
  tok_s: number | null;
  tok_s_source: string;
  fit?: { label: string; fits: boolean };
}
interface Suggestion {
  tag: string;
  size_gb: number;
  tok_s_est: number | null;
  usages: string[];
  pull: string;
}
interface Conseil {
  machine: { cpu: string; dedicated_gpu: boolean };
  available_gb: number;
  bandwidth_gbs: number | null;
  verdicts: Verdict[];
  models: ModelRow[];
  suggestions: Suggestion[];
}
interface Gpu {
  id: string;
  nom: string;
  vram_go: number;
  bw_gbs: number;
  median_speedup: number | null;
  fits: number;
  biggest: string | null;
}
interface GpuReport {
  gpus: Gpu[];
  verdict: { vram_go: number; gpu: string; text: string }[];
}
interface Machines {
  machines: { id: string; cpu: string; gpus: string[] }[];
  models: { model: string; tok_s: Record<string, number> }[];
}

const SOURCE: Record<string, string> = {
  packs: "mesuré aux épreuves",
  votes: "selon tes votes",
  vitesse: "vitesse seulement",
};
const USAGE: Record<string, string> = { code: "code", resume: "résumé", francais: "français", outils: "outils", general: "général" };

export default function Advice() {
  const [c, setC] = useState<Conseil | null>(null);
  const [g, setG] = useState<GpuReport | null>(null);
  const [m, setM] = useState<Machines | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState<string | null>(null);

  useEffect(() => {
    const get = <T,>(u: string) => fetch(u).then((r) => (r.ok ? (r.json() as Promise<T>) : Promise.reject(new Error(r.statusText))));
    get<Conseil>("/v1/conseil").then(setC).catch((e) => setError(String(e.message ?? e)));
    get<GpuReport>("/v1/conseil/gpu").then(setG).catch(() => {});
    get<Machines>("/v1/machines").then(setM).catch(() => {});
  }, []);

  if (error) return <p className="p-8 text-red-400">{error}</p>;
  if (!c) return <p className="p-8 text-sourd">Colisée fait le point sur ta machine…</p>;

  const copy = (t: string) => {
    navigator.clipboard?.writeText(t).then(() => {
      setCopied(t);
      setTimeout(() => setCopied(null), 1500);
    });
  };

  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-8 px-5 py-8">
      <header className="flex flex-wrap items-baseline gap-4">
        <a href="#/" className="text-2xl font-black tracking-tight">
          Colisée
        </a>
        <h1 className="text-xl font-bold text-or">Verdict et conseil</h1>
        <p className="w-full font-mono text-xs text-sourd">
          {c.machine.cpu} · {c.available_gb} Go disponibles · {c.machine.dedicated_gpu ? "GPU dédié" : "sans GPU dédié"} · bande passante
          effective {c.bandwidth_gbs ?? "?"} Go/s (calibrée sur tes combats)
        </p>
      </header>

      <section className="flex flex-col gap-3">
        <h2 className="font-mono text-xs uppercase tracking-widest text-sourd">Quel modèle garder pour quoi</h2>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {c.verdicts.map((v) => (
            <div key={v.usage} className={`flex flex-col gap-1 rounded-lg border bg-carte p-4 ${v.keep ? "border-ligne" : "border-dashed border-ligne"}`}>
              <span className="font-mono text-xs uppercase tracking-widest text-sourd">Pour {v.label}</span>
              {v.keep ? (
                <>
                  <span className="text-xl font-black text-or">{shortModel(v.keep)}</span>
                  <span className="text-sm text-sourd">{v.why}</span>
                  <span className="font-mono text-[11px] text-sourd">{v.source ? SOURCE[v.source] : ""}</span>
                  {v.fast && (
                    <span className="mt-1 text-sm">
                      Plus rapide : <b>{shortModel(v.fast.model)}</b>, ×{v.fast.speedup} pour {Math.round(v.fast.score * 100)} %
                    </span>
                  )}
                </>
              ) : (
                <span className="text-sm text-sourd">Pas encore de données : lance le pack « {USAGE[v.usage]} ».</span>
              )}
            </div>
          ))}
        </div>
      </section>

      <section className="flex flex-col gap-2">
        <h2 className="font-mono text-xs uppercase tracking-widest text-sourd">Tes modèles</h2>
        <table className="w-full border-separate border-spacing-y-1 whitespace-nowrap text-left text-sm">
          <thead className="font-mono text-[11px] uppercase tracking-widest text-sourd">
            <tr>
              <th className="px-3">Modèle</th>
              <th className="px-3">Paramètres</th>
              <th className="px-3 text-right">Mémoire</th>
              <th className="px-3 text-right">Débit</th>
              <th className="px-3">Où il tourne</th>
            </tr>
          </thead>
          <tbody>
            {c.models.map((r) => (
              <tr key={r.ref} className="bg-carte">
                <td className="rounded-l-md px-3 py-2 font-semibold">{shortModel(r.ref)}</td>
                <td className="px-3 py-2 font-mono text-sourd">
                  {r.params_b ?? "?"} Md{r.active_b ? ` (${r.active_b} actifs)` : ""} · {r.quant ?? "?"}
                </td>
                <td className="px-3 py-2 text-right font-mono">
                  {r.size_gb ?? "?"} Go <span className="text-xs text-sourd">{r.size_source}</span>
                </td>
                <td className="px-3 py-2 text-right font-mono">
                  {r.tok_s ?? "?"} tok/s <span className="text-xs text-sourd">{r.tok_s_source}</span>
                </td>
                <td className="rounded-r-md px-3 py-2 text-sourd">{r.fit?.label}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section className="flex flex-col gap-2">
        <h2 className="font-mono text-xs uppercase tracking-widest text-sourd">À essayer — tient sur ta machine (estimations)</h2>
        <div className="grid gap-2 sm:grid-cols-2">
          {c.suggestions.map((s) => (
            <div key={s.tag} className="flex items-center gap-3 rounded-md border border-ligne bg-carte px-4 py-2">
              <div className="min-w-0 flex-1">
                <span className="font-semibold">{s.tag}</span>
                <span className="ml-2 font-mono text-xs text-sourd">
                  {s.size_gb} Go · ~{s.tok_s_est ?? "?"} tok/s · {s.usages.map((u) => USAGE[u] ?? u).join(", ")}
                </span>
              </div>
              <button type="button" onClick={() => copy(s.pull)} className="shrink-0 rounded border border-ligne px-2 py-1 font-mono text-xs hover:border-sourd">
                {copied === s.pull ? "copié ✓" : s.pull}
              </button>
            </div>
          ))}
        </div>
        <p className="text-xs text-sourd">Catalogue intégré (mi-2026) : vérifie les étiquettes sur ollama.com/library. Puis lance un pack pour mesurer pour de vrai.</p>
      </section>

      {g && (
        <section className="flex flex-col gap-3">
          <h2 className="font-mono text-xs uppercase tracking-widest text-sourd">Et si tu achetais un GPU ? (estimations)</h2>
          <ul className="flex flex-col gap-1">
            {g.verdict.map((v) => (
              <li key={v.vram_go} className="rounded-md border-l-4 border-or bg-carte px-4 py-2 text-sm">
                {v.text}
              </li>
            ))}
          </ul>
          <table className="w-full border-separate border-spacing-y-1 whitespace-nowrap text-left text-sm">
            <thead className="font-mono text-[11px] uppercase tracking-widest text-sourd">
              <tr>
                <th className="px-3">GPU</th>
                <th className="px-3 text-right">VRAM</th>
                <th className="px-3 text-right">Bande passante</th>
                <th className="px-3 text-right">Débit de tes modèles</th>
                <th className="px-3 text-right">Modèles en VRAM</th>
                <th className="px-3">Le plus gros</th>
              </tr>
            </thead>
            <tbody>
              {g.gpus.map((x) => (
                <tr key={x.id} className="bg-carte">
                  <td className="rounded-l-md px-3 py-2 font-semibold">{x.nom}</td>
                  <td className="px-3 py-2 text-right font-mono">{x.vram_go} Go</td>
                  <td className="px-3 py-2 text-right font-mono">{x.bw_gbs} Go/s</td>
                  <td className="px-3 py-2 text-right font-mono font-bold text-or">×{x.median_speedup ?? "?"}</td>
                  <td className="px-3 py-2 text-right font-mono">{x.fits}</td>
                  <td className="rounded-r-md px-3 py-2 text-sourd">{x.biggest}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="text-xs text-sourd">
            Débit ≈ bande passante × 60 % ÷ taille lue par token, comparé à tes mesures. Ordres de grandeur pour choisir, pas des promesses.
          </p>
        </section>
      )}

      <ShareCommunity />

      {m && m.machines.length > 1 && (
        <section className="flex flex-col gap-2">
          <h2 className="font-mono text-xs uppercase tracking-widest text-sourd">Tes machines, mesurées (tok/s)</h2>
          <table className="w-full border-separate border-spacing-y-1 text-left text-sm">
            <thead className="font-mono text-[11px] text-sourd">
              <tr>
                <th className="px-3">Modèle</th>
                {m.machines.map((x) => (
                  <th key={x.id} className="px-3 text-right" title={x.gpus.join(", ")}>
                    {x.cpu}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {m.models.map((r) => (
                <tr key={r.model} className="bg-carte">
                  <td className="rounded-l-md px-3 py-2 font-semibold">{shortModel(r.model)}</td>
                  {m.machines.map((x) => (
                    <td key={x.id} className="px-3 py-2 text-right font-mono">
                      {r.tok_s[x.id] ?? "—"}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
      {m && m.machines.length <= 1 && (
        <p className="text-sm text-sourd">
          Pour comparer avec une autre machine : <code className="font-mono">colisee export resultats.json</code> là-bas, puis{" "}
          <code className="font-mono">colisee import resultats.json</code> ici.
        </p>
      )}
    </div>
  );
}

function ShareCommunity() {
  const [preview, setPreview] = useState<{ destination: string; payload: unknown } | null>(null);
  const [open, setOpen] = useState(false);
  const [ok, setOk] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [demo, setDemo] = useState(false);
  useEffect(() => {
    getVersion().then((v) => setDemo(v.demo)).catch(() => {});
    fetch("/v1/communaute/apercu").then((r) => r.json()).then(setPreview).catch(() => {});
  }, []);
  if (demo || !preview) return null;
  const send = async () => {
    setMsg("envoi…");
    const r = await fetch("/v1/communaute/envoyer", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ accord: true }),
    });
    const d = await r.json().catch(() => ({}));
    setMsg(r.ok ? (d.message ?? "envoyé ✓") : (d.detail ?? `erreur ${r.status}`));
  };
  return (
    <section className="flex flex-col gap-2 rounded-lg border border-ligne bg-carte p-4">
      <h2 className="font-mono text-xs uppercase tracking-widest text-sourd">Partager anonymement mes résultats</h2>
      <p className="text-sm text-sourd">
        Nourrit le classement communautaire par matériel ({preview.destination}). Part : ta machine en grandes lignes (CPU, RAM arrondie,
        GPU) et tes mesures (débit par modèle, scores aux packs). Jamais tes prompts, réponses ou votes. Rien ne part sans ton clic.
      </p>
      <button type="button" onClick={() => setOpen((o) => !o)} className="self-start text-sm text-brique underline-offset-2 hover:underline">
        {open ? "masquer" : "voir exactement ce qui partirait"}
      </button>
      {open && (
        <pre className="max-h-80 overflow-auto rounded bg-fond p-3 font-mono text-xs text-sourd">{JSON.stringify(preview.payload, null, 2)}</pre>
      )}
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={ok} onChange={(e) => setOk(e.target.checked)} />
        J'ai lu ce qui part et j'accepte de l'envoyer
      </label>
      <div className="flex items-center gap-3">
        <button
          type="button"
          disabled={!ok}
          onClick={send}
          className="rounded-md bg-brique px-4 py-1.5 text-sm font-bold text-fond disabled:opacity-40"
        >
          Envoyer
        </button>
        {msg && <span className="text-sm text-sourd">{msg}</span>}
      </div>
    </section>
  );
}

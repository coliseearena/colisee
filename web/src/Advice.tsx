import { useEffect, useState } from "react";
import { getVersion, req, shortModel } from "./api";
import { CATEGORY, lbl, useLang, useT } from "./i18n";
import { Badge, Button, Card, PageHeader, SectionTitle, TableWrap } from "./ui";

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

export default function Advice() {
  const t = useT();
  const { lang } = useLang();
  const [c, setC] = useState<Conseil | null>(null);
  const [g, setG] = useState<GpuReport | null>(null);
  const [m, setM] = useState<Machines | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const get = <T,>(u: string) => req(u).then((r) => (r.ok ? (r.json() as Promise<T>) : Promise.reject(new Error(r.statusText))));
    get<Conseil>("/v1/conseil").then(setC).catch((e) => setError(String(e.message ?? e)));
    get<GpuReport>("/v1/conseil/gpu").then(setG).catch(() => {});
    get<Machines>("/v1/machines").then(setM).catch(() => {});
  }, [lang]);

  if (error) return <p className="text-bad">{error}</p>;
  if (!c) return <p className="text-muted">{t("Colisée is sizing up your machine…", "Colisée fait le point sur ta machine…")}</p>;

  const SOURCE: Record<string, string> = {
    packs: t("measured on graded tasks", "mesuré aux épreuves"),
    votes: t("from your votes", "selon tes votes"),
    vitesse: t("speed only", "vitesse seulement"),
  };
  const usage = (u: string) => lbl(CATEGORY, u, lang);

  return (
    <div className="flex flex-col gap-8">
      <PageHeader
        title={t("Advice", "Conseil")}
        subtitle={
          <span className="font-mono text-xs">
            {c.machine.cpu} · {c.available_gb} {t("GB available", "Go disponibles")} · {c.machine.dedicated_gpu ? t("dedicated GPU", "GPU dédié") : t("no dedicated GPU", "sans GPU dédié")} ·{" "}
            {t("effective bandwidth", "bande passante effective")} {c.bandwidth_gbs ?? "?"} {t("GB/s (calibrated on your fights)", "Go/s (calibrée sur tes combats)")}
          </span>
        }
      />

      <section>
        <SectionTitle>{t("Which model to keep for what", "Quel modèle garder pour quoi")}</SectionTitle>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {c.verdicts.map((v) => (
            <Card key={v.usage} className={`flex flex-col gap-1.5 p-4 ${v.keep ? "" : "border-dashed"}`}>
              <span className="text-xs font-medium text-muted">{t("For ", "Pour ")}{v.label}</span>
              {v.keep ? (
                <>
                  <span className="text-lg font-semibold tracking-tight">{shortModel(v.keep)}</span>
                  <span className="text-sm text-muted">{v.why}</span>
                  {v.source && <span><Badge>{SOURCE[v.source]}</Badge></span>}
                  {v.fast && (
                    <span className="mt-1 text-sm">
                      {t("Faster: ", "Plus rapide : ")}
                      <b className="font-medium">{shortModel(v.fast.model)}</b>, ×{v.fast.speedup} {t("for", "pour")} {Math.round(v.fast.score * 100)} %
                    </span>
                  )}
                </>
              ) : (
                <span className="text-sm text-muted">{t(`No data yet: run a “${usage(v.usage)}” pack.`, `Pas encore de données : lance un pack « ${usage(v.usage)} ».`)}</span>
              )}
            </Card>
          ))}
        </div>
      </section>

      <section>
        <SectionTitle>{t("Your models", "Tes modèles")}</SectionTitle>
        <Card className="p-2 sm:p-3">
          <TableWrap>
            <table className="w-full min-w-[640px] text-left text-sm">
              <thead className="text-xs text-muted">
                <tr>
                  <th className="px-3 py-2 font-medium">{t("Model", "Modèle")}</th>
                  <th className="px-3 py-2 font-medium">{t("Parameters", "Paramètres")}</th>
                  <th className="px-3 py-2 text-right font-medium">{t("Memory", "Mémoire")}</th>
                  <th className="px-3 py-2 text-right font-medium">{t("Speed", "Débit")}</th>
                  <th className="px-3 py-2 font-medium">{t("Runs on", "Tourne")}</th>
                </tr>
              </thead>
              <tbody>
                {c.models.map((r) => (
                  <tr key={r.ref} className="border-t border-line">
                    <td className="px-3 py-2.5 font-medium">{shortModel(r.ref)}</td>
                    <td className="px-3 py-2.5 font-mono text-xs text-muted">
                      {r.params_b ?? "?"}B{r.active_b ? ` (${r.active_b} ${t("active", "actifs")})` : ""} · {r.quant ?? "?"}
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono tabular">
                      {r.size_gb ?? "?"} GB <span className="text-[11px] text-muted">{r.size_source === "measured" ? t("measured", "mesurée") : t("estimated", "estimée")}</span>
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono tabular">
                      {r.tok_s ?? "?"} tok/s <span className="text-[11px] text-muted">{r.tok_s_source === "measured" ? t("measured", "mesuré") : t("estimated", "estimé")}</span>
                    </td>
                    <td className="px-3 py-2.5 text-muted">{r.fit?.label}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </TableWrap>
        </Card>
      </section>

      <section>
        <SectionTitle action={<a href="#/modeles" className="text-sm text-accent hover:underline">{t("Manage models →", "Gérer les modèles →")}</a>}>
          {t("Worth trying — fits on your machine", "À essayer — tient sur ta machine")}
        </SectionTitle>
        <div className="grid gap-2 sm:grid-cols-2">
          {c.suggestions.map((s) => (
            <Card key={s.tag} className="flex items-center gap-3 px-4 py-3">
              <div className="min-w-0 flex-1">
                <span className="font-mono text-sm font-medium">{s.tag}</span>
                <span className="block truncate text-xs text-muted">
                  {s.size_gb} GB · ~{s.tok_s_est ?? "?"} tok/s · {s.usages.map(usage).join(", ")}
                </span>
              </div>
              <CopyButton text={s.pull} />
            </Card>
          ))}
        </div>
        <p className="mt-2 text-xs text-muted">
          {t("Estimates from a built-in catalogue (mid-2026) — check tags on ollama.com/library, then run a pack to measure for real.", "Estimations d'après un catalogue intégré (mi-2026) — vérifie les étiquettes sur ollama.com/library, puis lance un pack pour mesurer pour de vrai.")}
        </p>
      </section>

      {g && (
        <section>
          <SectionTitle>{t("What if you bought a GPU? (estimates)", "Et si tu achetais un GPU ? (estimations)")}</SectionTitle>
          <div className="mb-3 flex flex-col gap-2">
            {g.verdict.map((v) => (
              <div key={v.vram_go} className="rounded-lg border-l-4 border-gold bg-surface px-4 py-2.5 text-sm shadow-[0_1px_2px_rgba(16,24,40,.04)]">
                {v.text}
              </div>
            ))}
          </div>
          <Card className="p-2 sm:p-3">
            <TableWrap>
              <table className="w-full min-w-[620px] text-left text-sm">
                <thead className="text-xs text-muted">
                  <tr>
                    <th className="px-3 py-2 font-medium">GPU</th>
                    <th className="px-3 py-2 text-right font-medium">VRAM</th>
                    <th className="px-3 py-2 text-right font-medium">{t("Bandwidth", "Bande passante")}</th>
                    <th className="px-3 py-2 text-right font-medium">{t("Your models", "Tes modèles")}</th>
                    <th className="px-3 py-2 text-right font-medium">{t("Models in VRAM", "Modèles en VRAM")}</th>
                    <th className="px-3 py-2 font-medium">{t("Biggest", "Le plus gros")}</th>
                  </tr>
                </thead>
                <tbody>
                  {g.gpus.map((x) => (
                    <tr key={x.id} className="border-t border-line">
                      <td className="px-3 py-2.5 font-medium">{x.nom}</td>
                      <td className="px-3 py-2.5 text-right font-mono tabular">{x.vram_go} GB</td>
                      <td className="px-3 py-2.5 text-right font-mono tabular">{x.bw_gbs} GB/s</td>
                      <td className="px-3 py-2.5 text-right font-mono font-semibold text-accent tabular">×{x.median_speedup ?? "?"}</td>
                      <td className="px-3 py-2.5 text-right font-mono tabular">{x.fits}</td>
                      <td className="px-3 py-2.5 text-muted">{x.biggest}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </TableWrap>
          </Card>
          <p className="mt-2 text-xs text-muted">
            {t("Speed ≈ bandwidth × 60 % ÷ bytes read per token, compared with your measurements. Orders of magnitude to choose, not promises.", "Débit ≈ bande passante × 60 % ÷ octets lus par token, comparé à tes mesures. Des ordres de grandeur pour choisir, pas des promesses.")}
          </p>
        </section>
      )}

      <ShareCommunity />

      {m && m.machines.length > 1 && (
        <section>
          <SectionTitle>{t("Your machines, measured (tok/s)", "Tes machines, mesurées (tok/s)")}</SectionTitle>
          <Card className="p-2 sm:p-3">
            <TableWrap>
              <table className="w-full text-left text-sm">
                <thead className="text-xs text-muted">
                  <tr>
                    <th className="px-3 py-2 font-medium">{t("Model", "Modèle")}</th>
                    {m.machines.map((x) => (
                      <th key={x.id} className="px-3 py-2 text-right font-medium" title={x.gpus.join(", ")}>
                        {x.cpu}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {m.models.map((r) => (
                    <tr key={r.model} className="border-t border-line">
                      <td className="px-3 py-2.5 font-medium">{shortModel(r.model)}</td>
                      {m.machines.map((x) => (
                        <td key={x.id} className="px-3 py-2.5 text-right font-mono tabular">
                          {r.tok_s[x.id] ?? "—"}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </TableWrap>
          </Card>
        </section>
      )}
      {m && m.machines.length <= 1 && (
        <p className="text-sm text-muted">
          {t("To compare with another machine: ", "Pour comparer avec une autre machine : ")}
          <code className="font-mono text-fg">colisee export results.json</code> {t("there, then ", "là-bas, puis ")}
          <code className="font-mono text-fg">colisee import results.json</code> {t("here.", "ici.")}
        </p>
      )}
    </div>
  );
}

function CopyButton({ text }: { text: string }) {
  const t = useT();
  const [done, setDone] = useState(false);
  return (
    <button
      type="button"
      onClick={() =>
        navigator.clipboard?.writeText(text).then(() => {
          setDone(true);
          setTimeout(() => setDone(false), 1500);
        })
      }
      className="shrink-0 rounded-md border border-line bg-surface2 px-2 py-1 font-mono text-[11px] hover:border-accent"
      title={t("Copy", "Copier")}
    >
      {done ? t("copied ✓", "copié ✓") : text}
    </button>
  );
}

function ShareCommunity() {
  const t = useT();
  const [preview, setPreview] = useState<{ destination: string; payload: unknown } | null>(null);
  const [open, setOpen] = useState(false);
  const [ok, setOk] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [demo, setDemo] = useState(false);
  useEffect(() => {
    getVersion().then((v) => setDemo(v.demo)).catch(() => {});
    req("/v1/communaute/apercu").then((r) => r.json()).then(setPreview).catch(() => {});
  }, []);
  if (demo || !preview) return null;
  const send = async () => {
    setMsg(t("sending…", "envoi…"));
    const r = await req("/v1/communaute/envoyer", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ consent: true }) });
    const d = await r.json().catch(() => ({}));
    setMsg(r.ok ? (d.message ?? t("sent ✓", "envoyé ✓")) : (d.detail ?? `error ${r.status}`));
  };
  return (
    <Card className="flex flex-col gap-3 p-4 sm:p-5">
      <h2 className="font-semibold">{t("Share my results anonymously", "Partager anonymement mes résultats")}</h2>
      <p className="text-sm text-muted">
        {t(
          `Feeds the community leaderboard by hardware (${preview.destination}). What leaves: your machine in broad strokes (CPU, rounded RAM, GPU) and your measurements (speed per model, pack scores). Never your prompts, answers or votes. Nothing is sent without your click.`,
          `Alimente le classement communautaire par matériel (${preview.destination}). Ce qui part : ta machine en grandes lignes (CPU, RAM arrondie, GPU) et tes mesures (débit par modèle, scores aux packs). Jamais tes prompts, réponses ou votes. Rien ne part sans ton clic.`,
        )}
      </p>
      <button type="button" onClick={() => setOpen((o) => !o)} className="self-start text-sm text-accent hover:underline">
        {open ? t("hide", "masquer") : t("see exactly what would be sent", "voir exactement ce qui partirait")}
      </button>
      {open && <pre className="max-h-80 overflow-auto rounded-lg bg-surface2 p-3 font-mono text-xs text-muted">{JSON.stringify(preview.payload, null, 2)}</pre>}
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={ok} onChange={(e) => setOk(e.target.checked)} className="size-4 accent-[var(--c-accent)]" />
        {t("I have read what will be sent and I agree to send it", "J'ai lu ce qui part et j'accepte de l'envoyer")}
      </label>
      <div className="flex items-center gap-3">
        <Button variant="primary" size="sm" disabled={!ok} onClick={send}>
          {t("Send", "Envoyer")}
        </Button>
        {msg && <span className="text-sm text-muted">{msg}</span>}
      </div>
    </Card>
  );
}

import { useEffect, useState } from "react";
import { api, machineLine, shortModel, type PackRun } from "./api";
import ShareCard from "./ShareCard";

export default function PackRunView({ id }: { id: string }) {
  const [run, setRun] = useState<PackRun | null>(null);
  const [error, setError] = useState<string | null>(null);


  useEffect(() => {
    let stop = false;
    const load = () =>
      api
        .packRun(id)
        .then((r) => {
          if (stop) return;
          setRun(r);
          if (r.status !== "termine") setTimeout(load, 3000);
        })
        .catch((e) => setError(String(e.message ?? e)));
    load();
    return () => {
      stop = true;
    };
  }, [id]);

  if (error) return <p className="p-8 text-red-400">{error}</p>;
  if (!run) return <p className="p-8 text-sourd">Chargement de la série…</p>;
  const pct = run.total ? (run.done / run.total) * 100 : 0;

  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-6 px-5 py-8">
      <header className="flex flex-wrap items-baseline gap-4">
        <a href="#/" className="text-2xl font-black tracking-tight">
          Colisée
        </a>
        <h1 className="text-xl font-bold text-or">{run.titre}</h1>
        <span className="font-mono text-sm text-sourd">
          {run.status === "termine" ? "série terminée" : `épreuve ${Math.min(run.done + 1, run.total)} sur ${run.total}…`}
        </span>
        {run.status === "termine" && (
          <span className="ml-auto">
            <ShareCard
              filename={`colisee-${run.pack}-${run.id}.png`}
              build={() => ({
                kicker: `Pack · ${run.total} épreuves`,
                title: run.titre,
                machine: machineLine(run.machine),
                verdict: run.ranking[0] ? `Vainqueur : ${shortModel(run.ranking[0].model)}, ${run.ranking[0].perfect}/${run.ranking[0].graded} épreuves parfaites` : undefined,
                podium: run.ranking.map((r) => ({
                  name: shortModel(r.model),
                  main: r.score == null ? "—" : `${Math.round(r.score * 100)} %`,
                  detail: [r.arrival_avg != null ? `${r.arrival_avg.toFixed(1)} s` : null, r.tok_s_avg ? `${r.tok_s_avg} tok/s` : null].filter(Boolean).join(" · "),
                })),
              })}
            />
          </span>
        )}
      </header>
      <div className="h-1.5 overflow-hidden rounded bg-ligne">
        <div className="h-full bg-or transition-[width] duration-500" style={{ width: `${pct}%` }} />
      </div>

      <table className="w-full border-separate border-spacing-y-1.5 whitespace-nowrap text-left">
        <thead className="font-mono text-[11px] uppercase tracking-widest text-sourd">
          <tr>
            <th className="px-3">#</th>
            <th className="px-3">Modèle</th>
            <th className="px-3">Score</th>
            <th className="px-3 text-right">Épreuves parfaites</th>
            <th className="px-3 text-right">Victoires</th>
            <th className="px-3 text-right">Arrivée moy.</th>
            <th className="px-3 text-right">tok/s moy.</th>
          </tr>
        </thead>
        <tbody>
          {run.ranking.map((r, i) => (
            <tr key={r.model} className="bg-carte">
              <td className={`rounded-l-md px-3 py-3 font-mono text-lg font-bold ${i === 0 ? "text-or" : ""}`}>{i + 1}</td>
              <td className="px-3 py-3 font-semibold">{shortModel(r.model)}</td>
              <td className="w-1/3 px-3 py-3">
                <div className="flex items-center gap-3">
                  <span className="w-12 font-mono font-bold">{r.score == null ? "—" : `${Math.round(r.score * 100)} %`}</span>
                  <div className="h-2 flex-1 overflow-hidden rounded bg-ligne">
                    <div className={`h-full ${i === 0 ? "bg-or" : "bg-brique"}`} style={{ width: `${(r.score ?? 0) * 100}%` }} />
                  </div>
                </div>
              </td>
              <td className="px-3 py-3 text-right font-mono">
                {r.perfect} / {r.graded}
              </td>
              <td className="px-3 py-3 text-right font-mono">{r.wins}</td>
              <td className="px-3 py-3 text-right font-mono">{r.arrival_avg == null ? "—" : `${r.arrival_avg.toFixed(1)} s`}</td>
              <td className="rounded-r-md px-3 py-3 text-right font-mono">{r.tok_s_avg ?? "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>

      <section className="flex flex-col gap-2">
        <h2 className="font-mono text-xs uppercase tracking-widest text-sourd">Épreuves</h2>
        <div className="overflow-x-auto">
          <table className="w-full border-separate border-spacing-1 text-sm">
            <thead>
              <tr className="font-mono text-xs text-sourd">
                <th className="px-2 text-left">épreuve</th>
                {run.models.map((m) => (
                  <th key={m} className="px-2">
                    {shortModel(m)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {run.epreuves.map((ep) => (
                <tr key={ep.fight_id}>
                  <td className="rounded bg-carte px-3 py-2">
                    <a href={`#/combat/${ep.fight_id}`} className="font-semibold hover:text-brique" title={ep.prompt}>
                      {ep.epreuve}
                    </a>
                    <span className="ml-2 font-mono text-xs text-sourd">{ep.juge ?? "sans juge"}</span>
                  </td>
                  {run.models.map((m) => {
                    const c = ep.cells[m];
                    const s = c?.score;
                    const tone =
                      c == null || c.status !== "termine"
                        ? "text-sourd"
                        : s == null
                          ? "text-sourd"
                          : s === 1
                            ? "bg-vert/15 text-vert"
                            : s > 0
                              ? "bg-or/15 text-or"
                              : "bg-red-400/15 text-red-300";
                    const tip = c?.details.map((d) => `${d.ok ? "✓" : "✗"} ${d.check}${d.info ? ` (${d.info})` : ""}`).join("\n");
                    return (
                      <td key={m} title={tip} className={`rounded px-2 py-2 text-center font-mono ${tone} ${ep.winner === m ? "ring-1 ring-or" : ""}`}>
                        {c == null ? "…" : c.status !== "termine" ? (c.status === "en_cours" ? "écrit…" : c.status === "en_attente" ? "·" : c.status) : s == null ? "—" : `${Math.round(s * 100)} %`}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="text-xs text-sourd">
          Survole une case pour le détail du juge ; cadre doré = vainqueur de l'épreuve (score, puis vitesse). Clique une épreuve pour revoir la course.
        </p>
      </section>
    </div>
  );
}

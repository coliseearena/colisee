import { useEffect, useState } from "react";
import { api, machineLine, shortModel, type PackRun } from "./api";
import { tr, useT } from "./i18n";
import ShareCard from "./ShareCard";
import { Card, PageHeader, SectionTitle, TableWrap } from "./ui";

export default function PackRunView({ id }: { id: string }) {
  const t = useT();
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

  if (error) return <p className="text-bad">{error}</p>;
  if (!run) return <p className="text-muted">{t("Loading the run…", "Chargement de la série…")}</p>;
  const pct = run.total ? (run.done / run.total) * 100 : 0;

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title={run.titre}
        subtitle={run.status === "termine" ? t(`Run finished · ${run.total} tasks`, `Série terminée · ${run.total} épreuves`) : t(`Task ${Math.min(run.done + 1, run.total)} of ${run.total}…`, `Épreuve ${Math.min(run.done + 1, run.total)} sur ${run.total}…`)}
        action={
          run.status === "termine" ? (
            <ShareCard
              filename={`colisee-${run.pack}-${run.id}.png`}
              build={() => ({
                kicker: tr(`Pack · ${run.total} tasks`, `Pack · ${run.total} épreuves`),
                title: run.titre,
                machine: machineLine(run.machine),
                verdict: run.ranking[0]
                  ? tr(`Winner: ${shortModel(run.ranking[0].model)}, ${run.ranking[0].perfect}/${run.ranking[0].graded} perfect tasks`, `Vainqueur : ${shortModel(run.ranking[0].model)}, ${run.ranking[0].perfect}/${run.ranking[0].graded} épreuves parfaites`)
                  : undefined,
                podium: run.ranking.map((r) => ({
                  name: shortModel(r.model),
                  main: r.score == null ? "—" : `${Math.round(r.score * 100)} %`,
                  detail: [r.arrival_avg != null ? `${r.arrival_avg.toFixed(1)} s` : null, r.tok_s_avg ? `${r.tok_s_avg} tok/s` : null].filter(Boolean).join(" · "),
                })),
              })}
            />
          ) : undefined
        }
      />
      <div className="h-1.5 overflow-hidden rounded-full bg-surface2">
        <div className="h-full bg-gold transition-[width] duration-500" style={{ width: `${pct}%` }} />
      </div>

      <Card className="p-2 sm:p-3">
        <TableWrap>
          <table className="w-full min-w-[620px] text-left text-sm">
            <thead className="text-xs text-muted">
              <tr>
                <th className="px-3 py-2 font-medium">#</th>
                <th className="px-3 py-2 font-medium">{t("Model", "Modèle")}</th>
                <th className="px-3 py-2 font-medium">Score</th>
                <th className="px-3 py-2 text-right font-medium">{t("Perfect", "Parfaites")}</th>
                <th className="px-3 py-2 text-right font-medium">{t("Wins", "Victoires")}</th>
                <th className="px-3 py-2 text-right font-medium">{t("Avg finish", "Arrivée moy.")}</th>
                <th className="px-3 py-2 text-right font-medium">tok/s</th>
              </tr>
            </thead>
            <tbody>
              {run.ranking.map((r, i) => (
                <tr key={r.model} className="border-t border-line">
                  <td className={`px-3 py-3 font-mono font-semibold ${i === 0 ? "text-gold" : ""}`}>{i + 1}</td>
                  <td className="px-3 py-3 font-medium">{shortModel(r.model)}</td>
                  <td className="w-1/3 px-3 py-3">
                    <div className="flex items-center gap-3">
                      <span className="w-12 font-mono font-semibold tabular">{r.score == null ? "—" : `${Math.round(r.score * 100)} %`}</span>
                      <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-surface2">
                        <div className={`h-full ${i === 0 ? "bg-gold" : "bg-accent"}`} style={{ width: `${(r.score ?? 0) * 100}%` }} />
                      </div>
                    </div>
                  </td>
                  <td className="px-3 py-3 text-right font-mono tabular">
                    {r.perfect} / {r.graded}
                  </td>
                  <td className="px-3 py-3 text-right font-mono tabular">{r.wins}</td>
                  <td className="px-3 py-3 text-right font-mono tabular">{r.arrival_avg == null ? "—" : `${r.arrival_avg.toFixed(1)} s`}</td>
                  <td className="px-3 py-3 text-right font-mono tabular">{r.tok_s_avg ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableWrap>
      </Card>

      <section>
        <SectionTitle>{t("Tasks", "Épreuves")}</SectionTitle>
        <Card className="p-2 sm:p-3">
          <TableWrap>
            <table className="w-full min-w-[520px] border-separate border-spacing-1 text-sm">
              <thead>
                <tr className="text-xs text-muted">
                  <th className="px-2 text-left font-medium">{t("task", "épreuve")}</th>
                  {run.models.map((m) => (
                    <th key={m} className="px-2 font-medium">
                      {shortModel(m)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {run.epreuves.map((ep) => (
                  <tr key={ep.fight_id}>
                    <td className="rounded-md bg-surface2/60 px-3 py-2">
                      <a href={`#/combat/${ep.fight_id}`} className="font-medium hover:text-accent" title={ep.prompt}>
                        {ep.epreuve}
                      </a>
                      <span className="ml-2 font-mono text-[11px] text-muted">{ep.juge === "criteres" ? "criteria" : (ep.juge ?? t("no grader", "sans juge"))}</span>
                    </td>
                    {run.models.map((m) => {
                      const c = ep.cells[m];
                      const s = c?.score;
                      const tone =
                        c == null || c.status !== "termine" || s == null ? "text-muted" : s === 1 ? "bg-ok/10 text-ok" : s > 0 ? "bg-gold/10 text-gold" : "bg-bad/10 text-bad";
                      const tip = c?.details.map((d) => `${d.ok ? "✓" : "✗"} ${d.check}${d.info ? ` (${d.info})` : ""}`).join("\n");
                      return (
                        <td key={m} title={tip} className={`rounded-md px-2 py-2 text-center font-mono tabular ${tone} ${ep.winner === m ? "ring-1 ring-gold" : ""}`}>
                          {c == null ? "…" : c.status !== "termine" ? (c.status === "en_cours" ? t("writing…", "écrit…") : "·") : s == null ? "—" : `${Math.round(s * 100)} %`}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </TableWrap>
        </Card>
        <p className="mt-2 text-xs text-muted">
          {t(
            "Hover a cell for the grader's details; gold outline = task winner (score, then speed). Click a task to replay its race.",
            "Survole une case pour le détail du juge ; contour doré = vainqueur de l'épreuve (score, puis vitesse). Clique une épreuve pour revoir la course.",
          )}
        </p>
      </section>
    </div>
  );
}

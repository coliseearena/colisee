import { useEffect, useState } from "react";
import { api, shortModel, type Duel, type RankRow } from "./api";
import { CATEGORY, lbl, useLang, useT } from "./i18n";
import { Card, PageHeader, SectionTitle, TableWrap } from "./ui";

export default function Ranking() {
  const t = useT();
  const { lang } = useLang();
  const [cat, setCat] = useState("tous");
  const [source, setSource] = useState<"auto" | "votes">("auto");
  const [rows, setRows] = useState<RankRow[] | null>(null);
  const [duels, setDuels] = useState<Duel[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setRows(null);
    api.elo(cat, source).then((d) => setRows(d.ranking)).catch((e) => setError(String(e.message ?? e)));
  }, [cat, source]);
  useEffect(() => {
    api.duels(source).then(setDuels).catch(() => {});
  }, [source]);

  const tabs = ["tous", ...Object.keys(CATEGORY)];
  const shown = duels.filter((d) => cat === "tous" || d.category === cat);
  const maxElo = Math.max(1100, ...(rows ?? []).map((r) => r.elo));
  const minElo = Math.min(900, ...(rows ?? []).map((r) => r.elo));
  const outcome = (o: string) => (o === "egalite" ? t("tie", "égalité") : o === "tous_mauvais" ? t("all bad", "tous mauvais") : o);

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title={t("Rankings", "Classements")}
        subtitle={
          source === "auto"
            ? t(
                "Colisée ranking: in every fight the best automatic grade wins (packs), otherwise the first to finish (loading excluded). No model grades another.",
                "Classement Colisée : à chaque combat, le meilleur score au juge automatique gagne (packs), sinon le premier arrivé (chargement exclu). Aucun modèle n'en note un autre.",
              )
            : t("Your ranking: built only from your blind votes — quality, by your standards, on your tasks.", "Ton classement : calculé uniquement à partir de tes votes à l'aveugle — la qualité selon toi, sur tes tâches.")
        }
        action={
          <div className="flex rounded-lg border border-line bg-surface p-0.5" role="tablist">
            {(
              [
                ["auto", t("Colisée", "Colisée")],
                ["votes", t("My votes", "Mes votes")],
              ] as const
            ).map(([id, label]) => (
              <button
                key={id}
                type="button"
                role="tab"
                aria-selected={source === id}
                onClick={() => setSource(id)}
                className={`rounded-md px-3 py-1.5 text-sm font-medium ${source === id ? "bg-accent text-accent-fg" : "text-muted hover:text-fg"}`}
              >
                {label}
              </button>
            ))}
          </div>
        }
      />

      <nav className="-mx-4 flex gap-2 overflow-x-auto px-4 pb-1 sm:mx-0 sm:flex-wrap sm:px-0" aria-label={t("Categories", "Catégories")}>
        {tabs.map((c) => (
          <button
            key={c}
            type="button"
            onClick={() => setCat(c)}
            aria-current={cat === c}
            className={`shrink-0 rounded-full border px-3.5 py-1.5 text-sm ${cat === c ? "border-fg bg-fg text-bg" : "border-line text-muted hover:text-fg"}`}
          >
            {c === "tous" ? t("All", "Tous") : lbl(CATEGORY, c, lang)}
          </button>
        ))}
      </nav>

      {error && <p className="text-bad">{error}</p>}
      {rows && rows.length === 0 && (
        <Card className="p-6 text-sm text-muted">
          {source === "auto"
            ? t("No finished fight in this category yet.", "Pas encore de combat terminé dans cette catégorie.")
            : t("No vote in this category yet. Start a fight, watch the race, and vote for the best answer without seeing the names.", "Pas encore de vote dans cette catégorie. Lance un combat, regarde la course, et vote pour la meilleure réponse sans connaître les noms.")}
        </Card>
      )}
      {rows && rows.length > 0 && (
        <Card className="p-2 sm:p-3">
          <TableWrap>
            <table className="w-full min-w-[680px] text-left text-sm">
              <thead className="text-xs text-muted">
                <tr>
                  <th className="px-3 py-2 font-medium">#</th>
                  <th className="px-3 py-2 font-medium">{t("Model", "Modèle")}</th>
                  <th className="px-3 py-2 font-medium">ELO</th>
                  <th className="px-3 py-2 text-right font-medium">{t("Duels", "Duels")}</th>
                  <th className="px-3 py-2 text-right font-medium">{t("W / T / L", "V / N / D")}</th>
                  <th className="px-3 py-2 text-right font-medium" title={t("Mean over relay runs, loading excluded", "Moyenne hors parallèle, chargement exclu")}>
                    {t("Avg finish", "Arrivée moy.")}
                  </th>
                  <th className="px-3 py-2 text-right font-medium">tok/s</th>
                  <th className="px-3 py-2 text-right font-medium" title={t("Rank expected from model size", "Rang attendu d'après la taille")}>
                    {t("Expected", "Attendu")}
                  </th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => {
                  const diff = r.expected_rank ? r.expected_rank - r.rank : 0;
                  return (
                    <tr key={r.model} className="border-t border-line">
                      <td className={`px-3 py-3 font-mono font-semibold tabular ${r.rank === 1 ? "text-gold" : ""}`}>{r.rank}</td>
                      <td className="px-3 py-3">
                        <span className="font-medium">{shortModel(r.model)}</span>
                        {r.params_b != null && <span className="ml-2 font-mono text-xs text-muted">{r.params_b}B</span>}
                      </td>
                      <td className="w-1/4 px-3 py-3">
                        <div className="flex items-center gap-3">
                          <span className="w-11 font-mono font-semibold tabular">{r.elo}</span>
                          <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-surface2">
                            <div className={`h-full ${r.rank === 1 ? "bg-gold" : "bg-accent"}`} style={{ width: `${((r.elo - minElo) / (maxElo - minElo)) * 100}%` }} />
                          </div>
                        </div>
                      </td>
                      <td className="px-3 py-3 text-right font-mono tabular">{r.duels}</td>
                      <td className="px-3 py-3 text-right font-mono text-muted tabular">
                        {r.wins} / {r.ties} / {r.losses}
                      </td>
                      <td className="px-3 py-3 text-right font-mono tabular">{r.arrival_avg != null ? `${r.arrival_avg.toFixed(1)} s` : "—"}</td>
                      <td className="px-3 py-3 text-right font-mono tabular">{r.tok_s_avg ?? "—"}</td>
                      <td className="px-3 py-3 text-right font-mono tabular">
                        {r.expected_rank ?? "—"}
                        {diff !== 0 && <span className={`ml-1.5 text-xs ${diff > 0 ? "text-ok" : "text-bad"}`}>{diff > 0 ? `▲${diff}` : `▼${-diff}`}</span>}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </TableWrap>
        </Card>
      )}
      <p className="-mt-3 text-xs text-muted">
        {t(
          "ELO starts at 1000, K = 32. “Expected” ranks models by size: the gap shows where real use contradicts “bigger is better”.",
          "ELO : départ 1000, K = 32. « Attendu » classe les modèles par taille : l'écart montre où l'usage contredit « plus gros = meilleur ».",
        )}
      </p>

      <section>
        <SectionTitle>
          {source === "auto" ? t("Races", "Courses") : t("Your votes", "Tes votes")} <span className="font-normal text-muted">({shown.length})</span>
        </SectionTitle>
        <Card className="divide-y divide-line">
          {shown.length === 0 && <p className="px-4 py-3 text-sm text-muted">—</p>}
          {shown.map((d) => (
            <a key={d.fight_id} href={`#/combat/${d.fight_id}`} className="flex flex-col gap-1 px-4 py-3 hover:bg-surface2">
              <span className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
                <span className="text-xs text-muted">{lbl(CATEGORY, d.category, lang)}</span>
                <span className="font-medium text-gold">{d.winner ? `♛ ${shortModel(d.winner)}` : outcome(d.outcome)}</span>
                <span className="min-w-0 flex-1 truncate text-sm text-muted">{d.prompt}</span>
              </span>
              <span className="truncate font-mono text-xs text-muted">
                {d.models.map((m) => `${shortModel(m)} ${(d.deltas[m] ?? 0) >= 0 ? "+" : ""}${(d.deltas[m] ?? 0).toFixed(0)}`).join("  ·  ")}
              </span>
            </a>
          ))}
        </Card>
      </section>
    </div>
  );
}

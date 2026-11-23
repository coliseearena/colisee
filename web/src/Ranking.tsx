import { useEffect, useState } from "react";
import { api, CATEGORIES, shortModel, type Duel, type RankRow } from "./api";

const OUTCOME: Record<string, string> = { egalite: "égalité", tous_mauvais: "tous mauvais" };

export default function Ranking() {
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

  const tabs = [{ id: "tous", label: "Tous" }, ...CATEGORIES];
  const shown = duels.filter((d) => cat === "tous" || d.category === cat);
  const maxElo = Math.max(1100, ...(rows ?? []).map((r) => r.elo));
  const minElo = Math.min(900, ...(rows ?? []).map((r) => r.elo));

  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-6 px-5 py-8">
      <header className="flex flex-wrap items-baseline gap-4">
        <a href="#/" className="text-2xl font-black tracking-tight">
          Colisée
        </a>
        <h1 className="text-xl font-bold text-or">Classements</h1>
        <div className="ml-auto flex overflow-hidden rounded-md border border-ligne" role="tablist">
          {(
            [
              ["auto", "Classement Colisée"],
              ["votes", "Mon classement"],
            ] as const
          ).map(([id, label]) => (
            <button
              key={id}
              type="button"
              role="tab"
              aria-selected={source === id}
              onClick={() => setSource(id)}
              className={`px-4 py-2 text-sm font-semibold ${source === id ? "bg-brique text-fond" : "text-sourd hover:text-encre"}`}
            >
              {label}
            </button>
          ))}
        </div>
        <p className="w-full text-sm text-sourd">
          {source === "auto"
            ? "Basé sur la rapidité : à chaque combat, le premier arrivé (chargement exclu) bat les autres. Aucun modèle ne note les réponses."
            : "Calculé uniquement à partir de tes votes à l'aveugle : la qualité, selon toi, sur tes tâches."}{" "}
          ELO : départ 1000, K = 32. « Attendu » classe les modèles par taille : l'écart dit où
          l'usage contredit « plus gros = meilleur ».
        </p>
      </header>

      <nav className="flex flex-wrap gap-2" aria-label="Catégories">
        {tabs.map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => setCat(t.id)}
            aria-current={cat === t.id}
            className={`rounded-full border px-4 py-1.5 text-sm ${
              cat === t.id ? "border-or bg-or text-fond font-bold" : "border-ligne text-sourd hover:border-sourd"
            }`}
          >
            {t.label}
          </button>
        ))}
      </nav>

      {error && <p className="text-red-400">{error}</p>}
      {rows && rows.length === 0 && (
        <p className="rounded-lg border border-ligne bg-carte p-5 text-sourd">
          {source === "auto"
            ? "Pas encore de combat terminé dans cette catégorie."
            : "Pas encore de vote dans cette catégorie. Lance un combat, regarde la course, et vote pour la meilleure réponse sans connaître les noms."}
        </p>
      )}
      {rows && rows.length > 0 && (
        <table className="w-full border-separate border-spacing-y-1.5 text-left whitespace-nowrap [&_td]:whitespace-nowrap">
          <thead className="font-mono text-[11px] uppercase tracking-widest text-sourd">
            <tr>
              <th className="px-3">#</th>
              <th className="px-3">Modèle</th>
              <th className="px-3">ELO</th>
              <th className="px-3 text-right">Duels</th>
              <th className="px-3 text-right">V / N / D</th>
              <th className="px-3 text-right" title="Moyenne sur tous ses passages, chargement exclu">Arrivée moy.</th>
              <th className="px-3 text-right">tok/s moy.</th>
              <th className="px-3 text-right">Attendu</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => {
              const diff = r.expected_rank ? r.expected_rank - r.rank : 0;
              return (
                <tr key={r.model} className="bg-carte">
                  <td className={`rounded-l-md px-3 py-3 font-mono text-lg font-bold ${r.rank === 1 ? "text-or" : ""}`}>{r.rank}</td>
                  <td className="px-3 py-3">
                    <span className="font-semibold">{shortModel(r.model)}</span>
                    {r.params_b != null && <span className="ml-2 font-mono text-xs text-sourd">{r.params_b} Md</span>}
                  </td>
                  <td className="w-1/3 px-3 py-3">
                    <div className="flex items-center gap-3">
                      <span className="w-12 font-mono font-bold tabular-nums">{r.elo}</span>
                      <div className="h-2 flex-1 overflow-hidden rounded bg-ligne">
                        <div
                          className={`h-full ${r.rank === 1 ? "bg-or" : "bg-brique"}`}
                          style={{ width: `${((r.elo - minElo) / (maxElo - minElo)) * 100}%` }}
                        />
                      </div>
                    </div>
                  </td>
                  <td className="px-3 py-3 text-right font-mono">{r.duels}</td>
                  <td className="px-3 py-3 text-right font-mono text-sourd">
                    {r.wins} / {r.ties} / {r.losses}
                  </td>
                  <td className="px-3 py-3 text-right font-mono">{r.arrival_avg != null ? `${r.arrival_avg.toFixed(1)} s` : "—"}</td>
                  <td className="px-3 py-3 text-right font-mono">{r.tok_s_avg ?? "—"}</td>
                  <td className="rounded-r-md px-3 py-3 text-right font-mono">
                    {r.expected_rank ?? "—"}
                    {diff !== 0 && (
                      <span className={`ml-2 ${diff > 0 ? "text-vert" : "text-red-300"}`} title={diff > 0 ? "mieux que sa taille ne le laisse prévoir" : "moins bien que sa taille ne le laisse prévoir"}>
                        {diff > 0 ? `▲${diff}` : `▼${-diff}`}
                      </span>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}

      <section className="flex flex-col gap-2">
        <h2 className="font-mono text-xs uppercase tracking-widest text-sourd">
          {source === "auto" ? "Courses" : "Tes votes"} ({shown.length})
        </h2>
        {shown.map((d) => (
          <a
            key={d.fight_id}
            href={`#/combat/${d.fight_id}`}
            className="flex flex-wrap items-baseline gap-x-4 gap-y-1 rounded-md border border-ligne bg-carte px-4 py-3 hover:border-sourd"
          >
            <span className="font-mono text-xs text-sourd">{CATEGORIES.find((c) => c.id === d.category)?.label}</span>
            <span className="font-semibold text-or">
              {d.winner ? (
                <>
                  <CrownIcon /> {shortModel(d.winner)}
                </>
              ) : (
                (OUTCOME[d.outcome] ?? d.outcome)
              )}
            </span>
            <span className="min-w-0 flex-1 truncate text-sourd">« {d.prompt} »</span>
            <span className="w-full font-mono text-xs text-sourd">
              {d.models.map((m) => `${shortModel(m)} ${(d.deltas[m] ?? 0) >= 0 ? "+" : ""}${(d.deltas[m] ?? 0).toFixed(0)}`).join("  ·  ")}
            </span>
          </a>
        ))}
      </section>
    </div>
  );
}

function CrownIcon() {
  return (
    <svg viewBox="0 0 64 40" className="mb-0.5 inline h-3.5 w-5 align-middle" aria-label="vainqueur" role="img">
      <path d="M6 34 L10 10 L22 22 L32 4 L42 22 L54 10 L58 34 Z" fill="var(--color-or)" />
    </svg>
  );
}

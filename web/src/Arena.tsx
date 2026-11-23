import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  api,
  CATEGORIES,
  FINAL,
  gb,
  shortModel,
  shuffledOrder,
  type Entry,
  type Fight,
  type RevealItem,
  type TimelineItem,
} from "./api";
import { laneAt, raceDuration, winner, type Lane } from "./race";
import ShareCard from "./ShareCard";
import { machineLine } from "./api";

type View = "live" | "replay";
const SPEEDS = [1, 2, 4, 8];
// Une colonne par modèle sur grand écran ; empilées sur téléphone.
const COLS: Record<number, string> = { 2: "lg:grid-cols-2", 3: "lg:grid-cols-3", 4: "lg:grid-cols-4" };

export default function Arena({ id, initialSpeed = 1, initialAlign = false }: {
  id: string;
  initialSpeed?: number;
  initialAlign?: boolean;
}) {
  const [fight, setFight] = useState<Fight | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [view, setView] = useState<View>("live");
  const [T, setT] = useState(0); // horloge de la course (ms)
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(initialSpeed);
  const [align, setAlign] = useState(initialAlign);
  const [, tick] = useState(0);
  const liveStart = useRef<Record<string, number>>({});

  // Chargement + direct (SSE) tant que le combat n'est pas fini.
  useEffect(() => {
    let es: EventSource | null = null;
    let closed = false;
    api
      .fight(id)
      .then((f) => {
        if (closed) return;
        setFight(f);
        if (FINAL.has(f.status)) {
          if (f.vote?.outcome === "delegue") setAlign(true);
          startReplay();
          return;
        }
        es = new EventSource(`/v1/fights/${id}/events`);
        const on = (name: string, fn: (d: Record<string, unknown>) => void) =>
          es!.addEventListener(name, (ev) => fn(JSON.parse((ev as MessageEvent).data)));
        on("entry.start", (d) => {
          liveStart.current[d.slot as string] = performance.now();
          patch(d.slot as string, (e) => ({ ...e, status: "en_cours", timeline: [] }));
        });
        on("token", (d) =>
          patch(d.slot as string, (e) => ({
            ...e,
            timeline: [...(e.timeline ?? []), [d.t, d.kind, d.text] as TimelineItem],
          })),
        );
        on("entry.done", (d) =>
          patch(d.slot as string, (e) => ({
            ...e,
            status: "termine",
            metrics: d.metrics as Entry["metrics"],
            hardware: d.hardware as Entry["hardware"],
          })),
        );
        on("entry.error", (d) => patch(d.slot as string, (e) => ({ ...e, status: "erreur", error: String(d.error) })));
        on("fight.status", (d) => {
          setFight((f) => (f ? { ...f, status: String(d.status), mode: (d.mode as string) ?? f.mode } : f));
          if (FINAL.has(String(d.status))) {
            es?.close();
            api.fight(id).then((full) => {
              setFight(full);
              startReplay();
            });
          }
        });
      })
      .catch((e) => setError(String(e.message ?? e)));
    return () => {
      closed = true;
      es?.close();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  const patch = (slot: string, fn: (e: Entry) => Entry) =>
    setFight((f) => (f ? { ...f, entries: f.entries.map((e) => (e.slot === slot ? fn(e) : e)) } : f));

  const startReplay = useCallback(() => {
    setView("replay");
    setT(0);
    setPlaying(true);
  }, []);

  // Le juge travaille après le combat : on relit le verdict tant qu'il n'est pas rendu.
  const verdictPending =
    fight != null &&
    FINAL.has(fight.status) &&
    (!fight.verdict || fight.verdict.status === "en_attente" || fight.verdict.status === "en_cours");
  useEffect(() => {
    if (!verdictPending) return;
    const t = setInterval(() => {
      api.fight(id).then((f) =>
        setFight((cur) => (cur ? { ...cur, verdict: f.verdict, verdict_reveal: f.verdict_reveal } : f)),
      );
    }, 3000);
    return () => clearInterval(t);
  }, [verdictPending, id]);

  const duration = useMemo(() => (fight ? raceDuration(fight.entries, align) : 0), [fight, align]);

  // Horloge : rejoue à vitesse réelle (×speed) ; en direct, rafraîchit les chronos.
  useEffect(() => {
    let raf = 0;
    let last = performance.now();
    const loop = (now: number) => {
      const dt = now - last;
      last = now;
      if (view === "replay" && playing) {
        setT((t) => {
          const next = t + dt * speed;
          if (next >= duration + 400) {
            setPlaying(false);
            return duration + 400;
          }
          return next;
        });
      } else if (view === "live") tick((n) => n + 1);
      raf = requestAnimationFrame(loop);
    };
    raf = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(raf);
  }, [view, playing, speed, duration]);

  // Raccourcis : F plein écran, Espace pause, R rejouer.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement)?.tagName === "INPUT") return;
      if (e.key === "f" || e.key === "F") toggleFullscreen();
      if (e.key === " " && view === "replay") {
        e.preventDefault();
        setPlaying((p) => !p);
      }
      if ((e.key === "r" || e.key === "R") && fight && FINAL.has(fight.status)) startReplay();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [view, fight, startReplay]);

  if (error) return <p className="p-8 text-red-400">{error}</p>;
  if (!fight) return <p className="p-8 text-sourd">Ouverture de l'arène…</p>;

  const lanes: Lane[] = fight.entries.map((e) => {
    if (view === "replay") return laneAt(e, T, align);
    const start = liveStart.current[e.slot];
    const liveT = e.status === "en_cours" && start ? performance.now() - start : Infinity;
    return laneAt(e, liveT, false);
  });
  const raceOver = view === "replay" && T >= duration;
  // À l'aveugle : pas de couronne avant le vote (elle influencerait le choix).
  const vote = fight.vote ?? null;
  const verdict = fight.verdict ?? null;
  const blind = !vote;
  const delegated = vote?.outcome === "delegue";
  // Couronne : ton vote ; si tu as laissé Colisée choisir, le verdict du juge.
  const champ = delegated
    ? verdict?.status === "termine" && verdict.outcome === "gagnant"
      ? verdict.winner_slot
      : null
    : vote?.outcome === "gagnant"
      ? vote.winner_slot
      : null;
  const crowned = Boolean(champ) && (view !== "replay" || raceOver || lanes.find((l) => l.slot === champ)?.finished);
  const fastest = view === "replay" ? winner(fight.entries, align) : null;
  const display = shuffledOrder(fight.id, fight.entries.length);
  const revealOf = (slot: string) =>
    (delegated ? fight.verdict_reveal : fight.reveal)?.find((r) => r.slot === slot);
  const canVote = blind && FINAL.has(fight.status) && fight.entries.filter((e) => e.status === "termine").length >= 2;
  const order = [...lanes].filter((l) => l.finished).sort((a, b) => a.finishMs - b.finishMs);
  const maxRate = Math.max(20, ...fight.entries.map((e) => (e.metrics?.tok_s ?? 0) * 1.4));
  const machine = fight.machine;
  const n = fight.entries.length;

  return (
    <div className="flex min-h-screen flex-col gap-4 px-4 py-4 lg:h-screen [:fullscreen_&]:px-6 [:fullscreen_&]:py-6">
      <header className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <a href="#/" className="font-black text-2xl tracking-tight [:fullscreen_&]:hidden">
          Colisée
        </a>
        <p className="order-last w-full truncate text-lg text-sourd sm:order-none sm:w-auto sm:flex-1 sm:min-w-0" title={fight.prompt}>
          « {fight.prompt} »
        </p>
        <Badge>{view === "live" ? statusLabel(fight.status) : raceOver ? "course terminée" : "la course"}</Badge>
        {fight.mode && <Badge>{fight.mode === "relais" ? "couru en relais" : "couru en parallèle"}</Badge>}
        <div className="flex items-center gap-2 [:fullscreen_&]:hidden">
          {view === "replay" && (
            <>
              <Btn onClick={() => setPlaying((p) => !p)}>{playing ? "Pause" : "Lecture"}</Btn>
              <Btn onClick={startReplay}>Rejouer</Btn>
              <Btn onClick={() => setSpeed((s) => SPEEDS[(SPEEDS.indexOf(s) + 1) % SPEEDS.length])}>
                ×{speed}
              </Btn>
              <Btn onClick={() => setAlign((a) => !a)} active={align}>
                Départ au 1er token
              </Btn>
            </>
          )}
          {view === "live" && !FINAL.has(fight.status) && (
            <Btn onClick={() => api.cancel(fight.id)}>Annuler</Btn>
          )}
          <Btn onClick={toggleFullscreen}>Plein écran</Btn>
        </div>
      </header>

      {view === "replay" && (
        <div className="h-1 w-full overflow-hidden rounded bg-ligne" aria-hidden="true">
          <div className="h-full bg-or" style={{ width: `${duration ? Math.min(100, (T / duration) * 100) : 0}%` }} />
        </div>
      )}

      <main className={`grid flex-1 grid-cols-1 gap-3 sm:grid-cols-2 lg:min-h-0 ${COLS[n] ?? ""}`}>
        {display.map((i, pos) => {
          const lane = lanes[i];
          return (
            <Column
              key={lane.slot}
              lane={lane}
              entry={fight.entries[i]}
              pos={pos + 1}
              rank={order.findIndex((l) => l.slot === lane.slot) + 1}
              champion={Boolean(crowned) && lane.slot === champ}
              fastest={!blind && lane.slot === fastest && raceOver}
              blind={blind}
              reveal={revealOf(lane.slot)}
              maxRate={maxRate}
              memMax={machine ? (machine.dedicated_gpu ? machine.vram_total : machine.ram_total) : null}
              live={view === "live"}
            />
          );
        })}
      </main>

      {canVote && (
        <VoteBar
          fight={fight}
          positions={display.map((i, pos) => ({ slot: fight.entries[i].slot, pos: pos + 1, ok: fight.entries[i].status === "termine" }))}
          verdict={verdict}
          onVoted={(r) => {
            if (r.vote.outcome === "delegue") setAlign(true);
            setFight((f) => (f ? { ...f, vote: r.vote, reveal: r.reveal, category: r.vote.category } : f));
          }}
        />
      )}
      {vote && <VerdictPanel fight={fight} />}
      {vote && (
        <div className="flex flex-wrap items-center gap-3 rounded-lg border border-ligne bg-carte px-4 py-3 text-sm">
          <span className="font-semibold text-or">
            {vote.outcome === "gagnant"
              ? `Ton vote : ${shortModel(fight.entries.find((e) => e.slot === vote.winner_slot)?.model ?? "")}`
              : vote.outcome === "egalite"
                ? "Ton vote : égalité"
                : vote.outcome === "delegue"
                  ? "Tu as laissé Colisée choisir"
                  : "Ton vote : tous mauvais"}
          </span>
          <span className="text-sourd">
            catégorie {CATEGORIES.find((c) => c.id === vote.category)?.label ?? vote.category}
          </span>
          <a href="#/classement" className="text-brique underline-offset-2 hover:underline">
            voir le classement
          </a>
          <span className="ml-auto">
            <ShareCard build={() => fightCard(fight)} filename={`colisee-${fight.id}.png`} />
          </span>
          <button
            type="button"
            className="text-sourd underline-offset-2 hover:underline"
            onClick={() => api.unvote(fight.id).then(() => setFight((f) => (f ? { ...f, vote: null, reveal: [] } : f)))}
          >
            {delegated ? "voter moi-même" : "annuler mon vote"}
          </button>
        </div>
      )}

      <footer className="flex flex-wrap gap-x-6 gap-y-1 font-mono text-xs text-sourd">
        {machine && (
          <span>
            {machine.cpu} · {gb(machine.ram_total)} RAM ·{" "}
            {machine.dedicated_gpu ? `${gb(machine.vram_total)} VRAM` : "sans GPU dédié"}
          </span>
        )}
        <span>
          temp. {fight.options.temperature} · seed {fight.options.seed} · {fight.options.max_tokens} tokens max
        </span>
        {fight.mode === "relais" && view === "replay" && (
          <span>Relais rejoué en simultané : chaque modèle part de son propre départ, à sa vitesse réelle.</span>
        )}
      </footer>
    </div>
  );
}

function Column(props: {
  lane: Lane;
  entry: Entry;
  pos: number;
  rank: number;
  champion: boolean;
  fastest: boolean;
  blind: boolean;
  reveal?: RevealItem;
  maxRate: number;
  memMax: number | null;
  live: boolean;
}) {
  const { lane, entry, pos, rank, champion, fastest, blind, reveal, maxRate, memMax, live } = props;
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = box.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [lane.content, lane.reasoning]);

  const hw = entry.hardware;
  const dedicated = Boolean(hw?.gpu_dedicated);
  const mem = dedicated
    ? (hw?.placement?.size_vram ?? hw?.vram_peak ?? null)
    : (hw?.placement?.size ?? hw?.engine_rss_peak ?? null);
  const memShown = !blind && !lane.loading && mem != null;
  const finalRate = entry.metrics?.tok_s ?? null;
  const rate = lane.finished ? (finalRate ?? 0) : lane.rate;
  const [realName, realTag] = splitModel(lane.model);
  const name = blind ? `Combattant ${pos}` : realName;
  const tag = blind ? "identité masquée" : realTag;
  const waiting = entry.status === "en_attente" || (live && entry.status !== "termine" && !lane.tokens && entry.status !== "en_cours");

  return (
    <section
      className={`relative flex min-h-0 flex-col rounded-lg border bg-carte transition-colors ${
        champion ? "border-or shadow-[0_0_0_1px_var(--color-or),0_0_40px_-10px_var(--color-or)]" : "border-ligne"
      }`}
    >
      {champion && <Crown />}
      {champion && <Confetti />}
      <div className="flex items-start gap-3 border-b border-ligne p-3">
        <span
          className={`grid size-9 shrink-0 place-content-center rounded font-mono text-lg font-bold ${
            champion ? "bg-or text-fond" : "bg-ligne text-encre"
          }`}
        >
          {pos}
        </span>
        <div className="min-w-0 flex-1">
          <h2
            key={name}
            className="truncate text-lg font-bold leading-tight [:fullscreen_&]:text-xl"
            style={blind ? undefined : { animation: "reveal .5s ease-out both" }}
          >
            {name}
          </h2>
          <p className="truncate font-mono text-xs text-sourd">
            {tag}
            {reveal && (
              <span
                className={`ml-2 rounded px-1.5 py-0.5 ${reveal.delta >= 0 ? "bg-vert/15 text-vert" : "bg-red-400/15 text-red-300"}`}
                title={`ELO après ce vote : ${reveal.elo}`}
              >
                {reveal.delta >= 0 ? "+" : ""}
                {reveal.delta.toFixed(0)} ELO
              </span>
            )}
          </p>
        </div>

        <StatusChip lane={lane} entry={entry} rank={rank} waiting={waiting} />
      </div>

      <div className="grid grid-cols-3 gap-3 border-b border-ligne p-3">
        <Gauge label="tok/s" value={rate ? rate.toFixed(1) : "—"} pct={rate / maxRate} tone="brique" />
        <Gauge
          label={dedicated ? "VRAM" : "RAM modèle"}
          value={blind && !lane.loading ? "masqué" : memShown ? gb(mem) : "—"}
          pct={memShown && memMax ? mem! / memMax : 0}
          tone="or"
        />
        <Gauge label="chrono" value={fmtMs(lane.elapsedMs)} pct={null} tone="vert" />
      </div>

      <div ref={box} className="min-h-48 flex-1 overflow-y-auto lg:min-h-0 p-3 font-mono text-sm leading-relaxed [:fullscreen_&]:text-base">
        {lane.loading && !waiting && (
          <p className="animate-pulse text-sourd">{lane.tokens === 0 ? "chargement du modèle…" : ""}</p>
        )}
        {waiting && <p className="text-sourd">attend son tour…</p>}
        {lane.reasoning && (
          <p className="mb-3 whitespace-pre-wrap border-l-2 border-ligne pl-2 text-xs italic text-sourd">
            {lane.reasoning}
          </p>
        )}
        <p className={`whitespace-pre-wrap ${!lane.finished && lane.tokens ? "caret" : ""}`}>{lane.content}</p>
        {entry.error && <p className="mt-2 text-red-400">{entry.error}</p>}
      </div>

      <div className="flex justify-between border-t border-ligne px-3 py-2 font-mono text-xs text-sourd">
        <span>{lane.finished && entry.metrics ? entry.metrics.tokens : lane.tokens} tokens</span>
        <span>
          {entry.metrics?.ttft_s != null && lane.finished ? `1er token ${entry.metrics.ttft_s.toFixed(2)} s` : ""}
        </span>
        <span>
          {entry.score != null && lane.finished ? (
            <span
              className={entry.score === 1 ? "text-vert" : entry.score > 0 ? "text-or" : "text-red-300"}
              title={(entry.score_detail?.details ?? []).map((d) => `${d.ok ? "✓" : "✗"} ${d.check}${d.info ? ` (${d.info})` : ""}`).join("\n")}
            >
              juge {Math.round(entry.score * 100)} %
            </span>
          ) : blind ? (
            ""
          ) : fastest ? (
            "1er arrivé"
          ) : (
            placementLabel(entry)
          )}
        </span>
      </div>
    </section>
  );
}

function Gauge(p: { label: string; value: string; pct: number | null; tone: "brique" | "or" | "vert" }) {
  const color = { brique: "bg-brique", or: "bg-or", vert: "bg-vert" }[p.tone];
  return (
    <div className="flex flex-col gap-1">
      <span className="font-mono text-[10px] uppercase tracking-widest text-sourd">{p.label}</span>
      <span className="font-mono text-xl font-bold tabular-nums leading-none [:fullscreen_&]:text-2xl">{p.value}</span>
      {p.pct !== null && (
        <div className="h-1.5 overflow-hidden rounded bg-ligne">
          <div
            className={`h-full ${color} transition-[width] duration-300 ease-out`}
            style={{ width: `${Math.max(0, Math.min(1, p.pct)) * 100}%` }}
          />
        </div>
      )}
    </div>
  );
}

function StatusChip({ lane, entry, rank, waiting }: { lane: Lane; entry: Entry; rank: number; waiting: boolean }) {
  let txt = "écrit";
  let cls = "border-brique text-brique";
  if (entry.status === "erreur") [txt, cls] = ["erreur", "border-red-400 text-red-400"];
  else if (entry.status === "annule") [txt, cls] = ["annulé", "border-ligne text-sourd"];
  else if (waiting) [txt, cls] = ["en attente", "border-ligne text-sourd"];
  else if (lane.finished) [txt, cls] = [rank === 1 ? "1er" : `${rank}e`, rank === 1 ? "border-or text-or" : "border-ligne text-encre"];
  else if (lane.loading) [txt, cls] = ["chargement", "border-ligne text-sourd"];
  return <span className={`shrink-0 rounded border px-2 py-1 font-mono text-xs ${cls}`}>{txt}</span>;
}

function Crown() {
  return (
    <svg
      viewBox="0 0 64 40"
      className="absolute -top-7 left-1/2 z-10 w-16 -translate-x-1/2 drop-shadow-[0_2px_6px_rgba(0,0,0,.6)]"
      style={{ animation: "crown-in .6s ease-out both" }}
      role="img"
      aria-label="Vainqueur"
    >
      <path d="M6 34 L10 10 L22 22 L32 4 L42 22 L54 10 L58 34 Z" fill="var(--color-or)" stroke="#8a6d1f" strokeWidth="2" strokeLinejoin="round" />
      <rect x="6" y="32" width="52" height="6" rx="2" fill="#b8932f" />
      <circle cx="32" cy="22" r="3" fill="var(--color-brique)" />
    </svg>
  );
}

function Confetti() {
  // Sobre : une seule salve de 28 éclats, or et brique, qui retombe en 1,6 s.
  const bits = useMemo(
    () =>
      Array.from({ length: 28 }, (_, i) => ({
        dx: `${(Math.random() - 0.5) * 320}px`,
        dy: `${60 + Math.random() * 220}px`,
        rot: `${(Math.random() - 0.5) * 720}deg`,
        delay: `${Math.random() * 0.2}s`,
        color: i % 3 ? "var(--color-or)" : "var(--color-brique)",
        w: 4 + Math.random() * 5,
      })),
    [],
  );
  return (
    <div className="pointer-events-none absolute inset-x-0 top-0 z-10 flex justify-center" aria-hidden="true">
      {bits.map((b, i) => (
        <span
          key={i}
          className="absolute top-0 rounded-[1px]"
          style={
            {
              width: b.w,
              height: b.w * 1.6,
              background: b.color,
              "--dx": b.dx,
              "--dy": b.dy,
              "--rot": b.rot,
              animation: `confetti 1.6s cubic-bezier(.2,.6,.4,1) ${b.delay} both`,
            } as React.CSSProperties
          }
        />
      ))}
    </div>
  );
}

function Badge({ children }: { children: React.ReactNode }) {
  return <span className="rounded border border-ligne px-2 py-1 font-mono text-xs text-sourd">{children}</span>;
}

function Btn(p: { onClick: () => void; children: React.ReactNode; active?: boolean }) {
  return (
    <button
      type="button"
      onClick={p.onClick}
      className={`rounded-md border px-3 py-1.5 text-sm ${
        p.active ? "border-or text-or" : "border-ligne text-encre hover:border-sourd"
      }`}
    >
      {p.children}
    </button>
  );
}

function toggleFullscreen() {
  if (document.fullscreenElement) document.exitFullscreen();
  else document.documentElement.requestFullscreen().catch(() => {});
}

function fmtMs(ms: number): string {
  if (!Number.isFinite(ms)) return "—";
  return `${(ms / 1000).toFixed(1)} s`;
}

function splitModel(ref: string): [string, string] {
  const [backend, ...rest] = ref.split("/");
  const model = rest.join("/") || backend;
  const [name, tag] = model.split(":");
  return [name, [tag, backend].filter(Boolean).join(" · ")];
}

function placementLabel(e: Entry): string {
  const p = e.hardware?.placement;
  if (!p) return "";
  return { gpu: "100 % GPU", partiel: "déborde en RAM", cpu: "100 % CPU" }[p.mode];
}

function statusLabel(s: string): string {
  return { en_attente: "en file", en_cours: "en direct", termine: "terminé", annule: "annulé", erreur: "erreur", interrompu: "interrompu" }[s] ?? s;
}

function VoteBar(props: {
  fight: Fight;
  positions: { slot: string; pos: number; ok: boolean }[];
  verdict: Fight["verdict"];
  onVoted: (r: { vote: NonNullable<Fight["vote"]>; reveal: RevealItem[] }) => void;
}) {
  const { fight, positions, verdict, onVoted } = props;
  const ready = verdict?.status === "termine";
  const judgeLabel = "Laisser Colisée choisir (le plus rapide)";
  const [category, setCategory] = useState(fight.category || "general");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const send = (outcome: string, slot?: string) => {
    setBusy(true);
    api
      .vote(fight.id, { outcome, slot, category })
      .then(onVoted)
      .catch((e) => {
        setErr(String(e.message ?? e));
        setBusy(false);
      });
  };
  return (
    <section className="flex flex-wrap items-center gap-2 rounded-lg border border-or/60 bg-carte px-4 py-3">
      <span className="mr-2 font-semibold">Quelle réponse est la meilleure ?</span>
      {positions
        .filter((p) => p.ok)
        .map((p) => (
          <button
            key={p.slot}
            type="button"
            disabled={busy}
            onClick={() => send("gagnant", p.slot)}
            className="rounded-md bg-or px-3 py-1.5 font-bold text-fond disabled:opacity-50"
          >
            Combattant {p.pos}
          </button>
        ))}
      <button type="button" disabled={busy} onClick={() => send("egalite")} className="rounded-md border border-ligne px-3 py-1.5 hover:border-sourd">
        Égalité
      </button>
      <button type="button" disabled={busy} onClick={() => send("tous_mauvais")} className="rounded-md border border-ligne px-3 py-1.5 hover:border-sourd">
        Tous mauvais
      </button>
      <span className="mx-1 text-sourd">ou</span>
      <button
        type="button"
        disabled={busy || !ready}
        onClick={() => send("delegue")}
        title="Ne pas voter : Colisée couronne le premier arrivé (chargement exclu)"
        className={`rounded-md border px-3 py-1.5 ${ready ? "border-brique text-brique hover:bg-brique/10" : "border-ligne text-sourd"}`}
      >
        {judgeLabel}
      </button>
      <label className="ml-auto flex items-center gap-2 text-sm text-sourd">
        catégorie
        <select value={category} onChange={(e) => setCategory(e.target.value)} className="rounded border border-ligne bg-fond px-2 py-1 text-encre">
          {CATEGORIES.map((c) => (
            <option key={c.id} value={c.id}>
              {c.label}
            </option>
          ))}
        </select>
      </label>
      {err && <span className="w-full text-sm text-red-400">{err}</span>}
    </section>
  );
}

function VerdictPanel({ fight }: { fight: Fight }) {
  const v = fight.verdict;
  if (!v || v.status !== "termine") return null;
  const name = (slot: string) => shortModel(fight.entries.find((e) => e.slot === slot)?.model ?? slot);
  const scored = v.judge === "score+vitesse";
  const res =
    v.outcome === "gagnant" && v.winner_slot
      ? `Choix de Colisée : ${name(v.winner_slot)}${scored ? ", meilleur score au juge automatique" : ", le plus rapide"}`
      : v.outcome === "tous_mauvais"
        ? "Choix de Colisée : aucune réponse ne passe le juge"
        : "Choix de Colisée : ex æquo";
  const agree =
    fight.vote && fight.vote.outcome !== "delegue"
      ? fight.vote.outcome === v.outcome && fight.vote.winner_slot === v.winner_slot
      : null;
  return (
    <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1 rounded-lg border border-brique/50 bg-carte px-4 py-3 text-sm">
      <span className="font-semibold text-brique">{res}</span>
      {scored && (
        <span className="font-mono text-xs text-sourd">
          juge :{" "}
          {Object.entries(v.points ?? {})
            .sort((a, b) => b[1] - a[1])
            .map(([s, p]) => `${name(s)} ${Math.round(p * 100)} %`)
            .join(" · ")}
        </span>
      )}
      <span className="font-mono text-xs text-sourd">
        arrivée (chargement exclu) :{" "}
        {Object.entries(v.scores ?? {})
          .sort((a, b) => a[1] - b[1])
          .map(([s, t]) => `${name(s)} ${t.toFixed(1)} s`)
          .join(" · ")}
      </span>
      {agree !== null && (
        <span className={agree ? "text-vert" : "text-sourd"}>
          {agree ? "ton vote va au plus rapide" : "ton vote préfère un autre que le plus rapide"}
        </span>
      )}
    </div>
  );
}

/** Données de la carte d'un combat : classement du choix de Colisée (score, puis arrivée). */
function fightCard(f: Fight) {
  const v = f.verdict;
  const done = f.entries.filter((e) => e.status === "termine");
  const arrival = (slot: string) => v?.scores?.[slot] ?? done.find((e) => e.slot === slot)?.metrics?.gen_s ?? 0;
  const points = (slot: string) => v?.points?.[slot];
  const sorted = [...done].sort((a, b) => (points(b.slot) ?? 0) - (points(a.slot) ?? 0) || arrival(a.slot) - arrival(b.slot));
  const name = (e: Entry) => shortModel(e.model);
  const vote = f.vote;
  let verdict: string | undefined;
  if (vote && vote.outcome === "gagnant") {
    verdict = `Mon vote : ${name(f.entries.find((e) => e.slot === vote.winner_slot)!)}`;
  } else if (v?.outcome === "gagnant" && v.winner_slot) {
    verdict = `Choix de Colisée : ${name(f.entries.find((e) => e.slot === v.winner_slot)!)}${v.points ? " (meilleur score)" : " (le plus rapide)"}`;
  }
  return {
    kicker: f.epreuve ? `Épreuve ${f.epreuve}` : "Combat",
    title: f.prompt,
    verdict,
    machine: machineLine(f.machine),
    podium: sorted.map((e) => {
      const p = points(e.slot);
      const mem = e.hardware?.placement?.size ?? e.hardware?.engine_rss_peak;
      return {
        name: name(e),
        main: p != null ? `${Math.round(p * 100)} %` : `${arrival(e.slot).toFixed(1)} s`,
        detail: [
          p != null ? `${arrival(e.slot).toFixed(1)} s` : null,
          e.metrics?.tok_s ? `${e.metrics.tok_s.toFixed(1)} tok/s` : null,
          mem ? gb(mem) : null,
        ]
          .filter(Boolean)
          .join(" · "),
      };
    }),
  };
}

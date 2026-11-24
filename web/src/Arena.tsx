import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { api, FINAL, gb, machineLine, shortModel, shuffledOrder, type Entry, type Fight, type RevealItem, type TimelineItem } from "./api";
import { CATEGORY, lbl, STATUS, tr, useLang, useT } from "./i18n";
import { laneAt, raceDuration, winner, type Lane } from "./race";
import ShareCard from "./ShareCard";
import { Badge, Button, Card } from "./ui";

type View = "live" | "replay";
const SPEEDS = [1, 2, 4, 8];
// Une colonne par modèle sur grand écran (2 rangées au-delà de 4) ; empilées sur téléphone.
const COLS: Record<number, string> = {
  2: "lg:grid-cols-2",
  3: "lg:grid-cols-3",
  4: "lg:grid-cols-4",
  5: "lg:grid-cols-3",
  6: "lg:grid-cols-3",
};

export default function Arena({ id, initialSpeed = 1, initialAlign = false }: { id: string; initialSpeed?: number; initialAlign?: boolean }) {
  const t = useT();
  const { lang } = useLang();
  const [fight, setFight] = useState<Fight | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [view, setView] = useState<View>("live");
  const [T, setT] = useState(0); // horloge de la course (ms)
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(initialSpeed);
  const [align, setAlign] = useState(initialAlign);
  const [, tick] = useState(0);
  const liveStart = useRef<Record<string, number>>({});

  const startReplay = useCallback(() => {
    setView("replay");
    setT(0);
    setPlaying(true);
  }, []);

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
        on("token", (d) => patch(d.slot as string, (e) => ({ ...e, timeline: [...(e.timeline ?? []), [d.t, d.kind, d.text] as TimelineItem] })));
        on("entry.done", (d) =>
          patch(d.slot as string, (e) => ({ ...e, status: "termine", metrics: d.metrics as Entry["metrics"], hardware: d.hardware as Entry["hardware"] })),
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

  // Le verdict (vitesse, ou score aux épreuves jugées) arrive juste après le combat.
  const verdictPending = fight != null && FINAL.has(fight.status) && (!fight.verdict || fight.verdict.status !== "termine");
  useEffect(() => {
    if (!verdictPending) return;
    const timer = setInterval(() => {
      api.fight(id).then((f) => setFight((cur) => (cur ? { ...cur, verdict: f.verdict, verdict_reveal: f.verdict_reveal, entries: f.entries } : f)));
    }, 2000);
    return () => clearInterval(timer);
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
        setT((x) => {
          const next = x + dt * speed;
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
      const tag = (e.target as HTMLElement)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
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

  if (error) return <p className="text-bad">{error}</p>;
  if (!fight) return <p className="text-muted">{t("Opening the arena…", "Ouverture de l'arène…")}</p>;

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
  const revealOf = (slot: string) => (delegated ? fight.verdict_reveal : fight.reveal)?.find((r) => r.slot === slot);
  const canVote = blind && FINAL.has(fight.status) && fight.entries.filter((e) => e.status === "termine").length >= 2;
  const order = [...lanes].filter((l) => l.finished).sort((a, b) => a.finishMs - b.finishMs);
  const maxRate = Math.max(20, ...fight.entries.map((e) => (e.metrics?.tok_s ?? 0) * 1.4));
  const machine = fight.machine;
  const n = fight.entries.length;
  const colHeight = n > 4 ? "lg:h-[min(40vh,420px)]" : "lg:h-[min(64vh,680px)]";
  const o = fight.options;
  const extra = [o.top_k != null && `top-k ${o.top_k}`, o.top_p != null && `top-p ${o.top_p}`, o.repeat_penalty != null && `repeat ${o.repeat_penalty}`, o.num_ctx != null && `ctx ${o.num_ctx}`]
    .filter(Boolean)
    .join(" · ");

  return (
    <div className="flex flex-col gap-4 [:fullscreen_&]:h-dvh">
      <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <Badge tone={view === "live" && !FINAL.has(fight.status) ? "accent" : "neutral"}>
              {view === "live" ? (FINAL.has(fight.status) ? lbl(STATUS, fight.status, lang) : t("live", "en direct")) : raceOver ? t("race over", "course terminée") : t("replay", "la course")}
            </Badge>
            {fight.mode && <Badge>{fight.mode === "relais" ? t("run in relay", "couru en relais") : t("run in parallel", "couru en parallèle")}</Badge>}
            {fight.epreuve && <Badge>{fight.epreuve}</Badge>}
          </div>
          <h1 className="mt-2 line-clamp-2 text-lg font-semibold tracking-tight sm:text-xl" title={fight.prompt}>
            {fight.prompt}
          </h1>
        </div>
        <div className="flex flex-wrap items-center gap-2 lg:flex-nowrap [:fullscreen_&]:hidden">
          {view === "replay" && (
            <>
              <Button size="sm" onClick={() => setPlaying((p) => !p)}>
                {playing ? t("Pause", "Pause") : t("Play", "Lecture")}
              </Button>
              <Button size="sm" onClick={startReplay}>
                {t("Replay", "Rejouer")}
              </Button>
              <Button size="sm" onClick={() => setSpeed((s) => SPEEDS[(SPEEDS.indexOf(s) + 1) % SPEEDS.length])}>
                ×{speed}
              </Button>
              <Button size="sm" onClick={() => setAlign((a) => !a)} className={align ? "border-accent text-accent" : ""} aria-pressed={align}>
                {t("Start at 1st token", "Départ au 1er token")}
              </Button>
            </>
          )}
          {view === "live" && !FINAL.has(fight.status) && (
            <Button size="sm" variant="danger" onClick={() => api.cancel(fight.id)}>
              {t("Cancel", "Annuler")}
            </Button>
          )}
          <Button size="sm" variant="ghost" onClick={toggleFullscreen} title={t("Full screen (F)", "Plein écran (F)")}>
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
              <path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5" />
            </svg>
            <span className="hidden sm:inline">{t("Full screen", "Plein écran")}</span>
          </Button>
        </div>
      </div>

      {view === "replay" && (
        <div className="h-1 w-full overflow-hidden rounded-full bg-surface2" aria-hidden="true">
          <div className="h-full bg-gold" style={{ width: `${duration ? Math.min(100, (T / duration) * 100) : 0}%` }} />
        </div>
      )}

      <div className={`mt-2 grid grid-cols-1 gap-3 sm:grid-cols-2 ${COLS[n] ?? ""} [:fullscreen_&]:min-h-0 [:fullscreen_&]:flex-1`}>
        {display.map((i, pos) => {
          const lane = lanes[i];
          return (
            <Column
              key={lane.slot}
              heightClass={colHeight}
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
      </div>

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
        <Card className="flex flex-col gap-3 p-4 sm:flex-row sm:flex-wrap sm:items-center">
          <span className="font-medium">
            {vote.outcome === "gagnant"
              ? t("Your vote: ", "Ton vote : ") + shortModel(fight.entries.find((e) => e.slot === vote.winner_slot)?.model ?? "")
              : vote.outcome === "egalite"
                ? t("Your vote: tie", "Ton vote : égalité")
                : vote.outcome === "delegue"
                  ? t("You let Colisée pick", "Tu as laissé Colisée choisir")
                  : t("Your vote: all bad", "Ton vote : tous mauvais")}
          </span>
          <span className="text-sm text-muted">{lbl(CATEGORY, vote.category, lang)}</span>
          <a href="#/classement" className="text-sm text-accent hover:underline">
            {t("See rankings →", "Voir les classements →")}
          </a>
          <div className="flex flex-wrap items-center gap-2 sm:ml-auto">
            <ShareCard build={() => fightCard(fight)} filename={`colisee-${fight.id}.png`} />
            <Button size="sm" variant="ghost" onClick={() => api.unvote(fight.id).then(() => setFight((f) => (f ? { ...f, vote: null, reveal: [] } : f)))}>
              {delegated ? t("Vote myself", "Voter moi-même") : t("Undo my vote", "Annuler mon vote")}
            </Button>
          </div>
        </Card>
      )}

      <footer className="flex flex-col gap-1 text-xs text-muted sm:flex-row sm:flex-wrap sm:gap-x-5">
        {machine && <span className="font-mono">{machineLine(machine)}</span>}
        <span className="font-mono">
          temp {o.temperature} · seed {o.seed} · {o.max_tokens} tokens max{extra ? ` · ${extra}` : ""}
        </span>
        {fight.mode === "relais" && view === "replay" && (
          <span>{t("Relay replayed side by side: each model starts at its own start, at its real speed.", "Relais rejoué en simultané : chaque modèle part de son propre départ, à sa vitesse réelle.")}</span>
        )}
      </footer>
    </div>
  );
}

function Column(props: {
  heightClass: string;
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
  const t = useT();
  const { heightClass, lane, entry, pos, rank, champion, fastest, blind, reveal, maxRate, memMax, live } = props;
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = box.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [lane.content, lane.reasoning]);

  const hw = entry.hardware;
  const dedicated = Boolean(hw?.gpu_dedicated);
  const mem = dedicated ? (hw?.placement?.size_vram ?? hw?.vram_peak ?? null) : (hw?.placement?.size ?? hw?.engine_rss_peak ?? null);
  const memShown = !blind && !lane.loading && mem != null;
  const rate = lane.finished ? (entry.metrics?.tok_s ?? 0) : lane.rate;
  const [realName, realTag] = splitModel(lane.model);
  const name = blind ? t(`Contender ${pos}`, `Combattant ${pos}`) : realName;
  const tag = blind ? t("identity hidden", "identité masquée") : realTag;
  const waiting = entry.status === "en_attente" || (live && entry.status !== "termine" && !lane.tokens && entry.status !== "en_cours");

  return (
    <section
      className={`relative flex h-[22rem] min-h-0 flex-col rounded-xl border bg-surface transition-shadow sm:h-[26rem] ${heightClass} [:fullscreen_&]:h-auto ${
        champion ? "border-gold shadow-[0_0_0_1px_var(--c-gold),0_12px_40px_-16px_var(--c-gold)]" : "border-line"
      }`}
    >
      {champion && <Crown />}
      {champion && <Confetti />}
      <div className="flex items-start gap-3 border-b border-line px-3 py-2.5">
        <span className={`grid size-8 shrink-0 place-content-center rounded-lg font-mono text-sm font-semibold ${champion ? "bg-gold text-surface" : "bg-surface2 text-fg"}`}>
          {pos}
        </span>
        <div className="min-w-0 flex-1">
          <h2 key={name} className="truncate font-semibold leading-tight" style={blind ? undefined : { animation: "reveal .5s ease-out both" }}>
            {name}
          </h2>
          <p className="truncate font-mono text-[11px] text-muted">
            {tag}
            {reveal && (
              <span className={`ml-2 rounded px-1.5 py-0.5 ${reveal.delta >= 0 ? "bg-ok/10 text-ok" : "bg-bad/10 text-bad"}`} title={`ELO ${reveal.elo}`}>
                {reveal.delta >= 0 ? "+" : ""}
                {reveal.delta.toFixed(0)} ELO
              </span>
            )}
          </p>
        </div>
        <StatusChip lane={lane} entry={entry} rank={rank} waiting={waiting} />
      </div>

      <div className="grid grid-cols-3 gap-3 border-b border-line px-3 py-2.5">
        <Gauge label="tok/s" value={rate ? rate.toFixed(1) : "—"} pct={rate / maxRate} color="bg-accent" />
        <Gauge
          label={dedicated ? "VRAM" : t("Model RAM", "RAM modèle")}
          value={blind && !lane.loading ? t("hidden", "masqué") : memShown ? gb(mem) : "—"}
          pct={memShown && memMax ? mem! / memMax : 0}
          color="bg-gold"
        />
        <Gauge label={t("time", "chrono")} value={fmtMs(lane.elapsedMs)} pct={null} color="bg-ok" />
      </div>

      <div ref={box} className="min-h-0 flex-1 overflow-y-auto px-3 py-2.5 font-mono text-[13px] leading-relaxed [:fullscreen_&]:text-[15px]">
        {lane.loading && !waiting && <p className="animate-pulse text-muted">{lane.tokens === 0 ? t("loading the model…", "chargement du modèle…") : ""}</p>}
        {waiting && <p className="text-muted">{t("waiting for its turn…", "attend son tour…")}</p>}
        {lane.reasoning && <p className="mb-3 whitespace-pre-wrap border-l-2 border-line pl-2 text-xs italic text-muted">{lane.reasoning}</p>}
        <p className={`whitespace-pre-wrap break-words ${!lane.finished && lane.tokens ? "caret" : ""}`}>{lane.content}</p>
        {entry.error && <p className="mt-2 text-bad">{entry.error}</p>}
      </div>

      <div className="flex justify-between gap-2 whitespace-nowrap border-t border-line px-3 py-2 font-mono text-[11px] text-muted [&>span]:truncate">
        <span>{lane.finished && entry.metrics ? entry.metrics.tokens : lane.tokens} tokens</span>
        <span>{entry.metrics?.ttft_s != null && lane.finished ? `${t("1st token", "1er token")} ${entry.metrics.ttft_s.toFixed(2)} s` : ""}</span>
        <span>
          {entry.score != null && lane.finished ? (
            <span
              className={entry.score === 1 ? "text-ok" : entry.score > 0 ? "text-gold" : "text-bad"}
              title={(entry.score_detail?.details ?? []).map((d) => `${d.ok ? "✓" : "✗"} ${d.check}${d.info ? ` (${d.info})` : ""}`).join("\n")}
            >
              {t("grader", "juge")} {Math.round(entry.score * 100)} %
            </span>
          ) : blind ? (
            ""
          ) : fastest ? (
            t("1st to finish", "1er arrivé")
          ) : (
            placementLabel(entry)
          )}
        </span>
      </div>
    </section>
  );
}

function Gauge(p: { label: string; value: string; pct: number | null; color: string }) {
  return (
    <div className="flex min-w-0 flex-col gap-1">
      <span className="text-[10px] font-medium uppercase tracking-wider text-muted">{p.label}</span>
      <span className="truncate font-mono text-base font-semibold leading-none tabular sm:text-lg [:fullscreen_&]:text-xl">{p.value}</span>
      {p.pct !== null && (
        <div className="h-1 overflow-hidden rounded-full bg-surface2">
          <div className={`h-full ${p.color} transition-[width] duration-300 ease-out`} style={{ width: `${Math.max(0, Math.min(1, p.pct)) * 100}%` }} />
        </div>
      )}
    </div>
  );
}

function StatusChip({ lane, entry, rank, waiting }: { lane: Lane; entry: Entry; rank: number; waiting: boolean }) {
  const t = useT();
  let txt: ReactNode = t("writing", "écrit");
  let tone: "accent" | "neutral" | "gold" | "bad" = "accent";
  if (entry.status === "erreur") [txt, tone] = [t("error", "erreur"), "bad"];
  else if (entry.status === "annule") [txt, tone] = [t("cancelled", "annulé"), "neutral"];
  else if (waiting) [txt, tone] = [t("queued", "en attente"), "neutral"];
  else if (lane.finished) [txt, tone] = [ordinal(rank), rank === 1 ? "gold" : "neutral"];
  else if (lane.loading) [txt, tone] = [t("loading", "chargement"), "neutral"];
  return <Badge tone={tone}>{txt}</Badge>;
}

function ordinal(n: number): string {
  if (tr("en", "fr") === "fr") return n === 1 ? "1er" : `${n}e`;
  const s = n % 10 === 1 && n !== 11 ? "st" : n % 10 === 2 && n !== 12 ? "nd" : n % 10 === 3 && n !== 13 ? "rd" : "th";
  return `${n}${s}`;
}

function Crown() {
  return (
    <svg
      viewBox="0 0 64 40"
      className="absolute -top-6 left-1/2 z-10 w-14 drop-shadow-[0_2px_4px_rgba(0,0,0,.25)]"
      style={{ animation: "crown-in .6s ease-out both", transform: "translateX(-50%)" }}
      role="img"
      aria-label={tr("Winner", "Vainqueur")}
    >
      <path d="M6 34 L10 10 L22 22 L32 4 L42 22 L54 10 L58 34 Z" fill="var(--c-gold)" stroke="rgba(0,0,0,.15)" strokeWidth="2" strokeLinejoin="round" />
      <rect x="6" y="32" width="52" height="6" rx="2" fill="var(--c-gold)" />
      <circle cx="32" cy="22" r="3" fill="var(--c-accent)" />
    </svg>
  );
}

function Confetti() {
  // Sobre : une seule salve de 28 éclats qui retombe en 1,6 s.
  const bits = useMemo(
    () =>
      Array.from({ length: 28 }, (_, i) => ({
        dx: `${(Math.random() - 0.5) * 320}px`,
        dy: `${60 + Math.random() * 220}px`,
        rot: `${(Math.random() - 0.5) * 720}deg`,
        delay: `${Math.random() * 0.2}s`,
        color: i % 3 ? "var(--c-gold)" : "var(--c-accent)",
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
          style={{ width: b.w, height: b.w * 1.6, background: b.color, "--dx": b.dx, "--dy": b.dy, "--rot": b.rot, animation: `confetti 1.6s cubic-bezier(.2,.6,.4,1) ${b.delay} both` } as CSSProperties}
        />
      ))}
    </div>
  );
}

function toggleFullscreen() {
  if (document.fullscreenElement) document.exitFullscreen();
  else document.documentElement.requestFullscreen().catch(() => {});
}

function fmtMs(ms: number): string {
  return Number.isFinite(ms) ? `${(ms / 1000).toFixed(1)} s` : "—";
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
  return { gpu: "100 % GPU", partiel: tr("spills to RAM", "déborde en RAM"), cpu: "100 % CPU" }[p.mode];
}

function VoteBar(props: {
  fight: Fight;
  positions: { slot: string; pos: number; ok: boolean }[];
  verdict: Fight["verdict"];
  onVoted: (r: { vote: NonNullable<Fight["vote"]>; reveal: RevealItem[] }) => void;
}) {
  const t = useT();
  const { lang } = useLang();
  const { fight, positions, verdict, onVoted } = props;
  const ready = verdict?.status === "termine";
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
    <Card className="border-gold/50 p-4">
      <div className="flex flex-col gap-3 lg:flex-row lg:items-center">
        <span className="font-semibold">{t("Which answer is best?", "Quelle réponse est la meilleure ?")}</span>
        <div className="flex flex-wrap gap-2">
          {positions
            .filter((p) => p.ok)
            .map((p) => (
              <Button key={p.slot} variant="primary" size="sm" disabled={busy} onClick={() => send("gagnant", p.slot)}>
                {t(`Contender ${p.pos}`, `Combattant ${p.pos}`)}
              </Button>
            ))}
          <Button size="sm" disabled={busy} onClick={() => send("egalite")}>
            {t("Tie", "Égalité")}
          </Button>
          <Button size="sm" disabled={busy} onClick={() => send("tous_mauvais")}>
            {t("All bad", "Tous mauvais")}
          </Button>
        </div>
        <div className="flex flex-wrap items-center gap-2 lg:ml-auto">
          <Button
            size="sm"
            disabled={busy || !ready}
            onClick={() => send("delegue")}
            title={t("Don't vote: Colisée crowns the best graded score, or the first to finish", "Ne pas voter : Colisée couronne le meilleur score au juge, sinon le premier arrivé")}
            className="!border-accent/50 !text-accent"
          >
            {t("Let Colisée pick", "Laisser Colisée choisir")}
          </Button>
          <select value={category} onChange={(e) => setCategory(e.target.value)} className="h-8 rounded-lg border border-line bg-surface px-2 text-sm" aria-label={t("Category", "Catégorie")}>
            {Object.keys(CATEGORY).map((c) => (
              <option key={c} value={c}>
                {lbl(CATEGORY, c, lang)}
              </option>
            ))}
          </select>
        </div>
      </div>
      {err && <p className="mt-2 text-sm text-bad">{err}</p>}
    </Card>
  );
}

function VerdictPanel({ fight }: { fight: Fight }) {
  const t = useT();
  const v = fight.verdict;
  if (!v || v.status !== "termine") return null;
  const name = (slot: string) => shortModel(fight.entries.find((e) => e.slot === slot)?.model ?? slot);
  const scored = v.judge === "score+vitesse";
  const res =
    v.outcome === "gagnant" && v.winner_slot
      ? t(`Colisée's pick: ${name(v.winner_slot)}`, `Choix de Colisée : ${name(v.winner_slot)}`) +
        (scored ? t(", best automatic grade", ", meilleur score au juge automatique") : t(", first to finish", ", le plus rapide"))
      : v.outcome === "tous_mauvais"
        ? t("Colisée's pick: no answer passes the grader", "Choix de Colisée : aucune réponse ne passe le juge")
        : t("Colisée's pick: tie", "Choix de Colisée : ex æquo");
  const agree = fight.vote && fight.vote.outcome !== "delegue" ? fight.vote.outcome === v.outcome && fight.vote.winner_slot === v.winner_slot : null;
  return (
    <Card className="flex flex-col gap-1.5 p-4 text-sm">
      <span className="font-semibold text-accent">{res}</span>
      {scored && (
        <span className="font-mono text-xs text-muted">
          {t("grader", "juge")}:{" "}
          {Object.entries(v.points ?? {})
            .sort((a, b) => b[1] - a[1])
            .map(([s, p]) => `${name(s)} ${Math.round(p * 100)} %`)
            .join(" · ")}
        </span>
      )}
      <span className="font-mono text-xs text-muted">
        {t("finish (loading excluded)", "arrivée (chargement exclu)")}:{" "}
        {Object.entries(v.scores ?? {})
          .sort((a, b) => a[1] - b[1])
          .map(([s, x]) => `${name(s)} ${x.toFixed(1)} s`)
          .join(" · ")}
      </span>
      {agree !== null && (
        <span className={agree ? "text-ok" : "text-muted"}>
          {agree ? t("You agree with Colisée.", "Tu es d'accord avec Colisée.") : t("You picked differently from Colisée.", "Ton choix diffère de celui de Colisée.")}
        </span>
      )}
    </Card>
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
    verdict = tr("My vote: ", "Mon vote : ") + name(f.entries.find((e) => e.slot === vote.winner_slot)!);
  } else if (v?.outcome === "gagnant" && v.winner_slot) {
    verdict =
      tr("Colisée's pick: ", "Choix de Colisée : ") +
      name(f.entries.find((e) => e.slot === v.winner_slot)!) +
      (v.points ? tr(" (best grade)", " (meilleur score)") : tr(" (first to finish)", " (le plus rapide)"));
  }
  return {
    kicker: f.epreuve ? `${tr("Task", "Épreuve")} ${f.epreuve}` : tr("Fight", "Combat"),
    title: f.prompt,
    verdict,
    machine: machineLine(f.machine),
    podium: sorted.map((e) => {
      const p = points(e.slot);
      const mem = e.hardware?.placement?.size ?? e.hardware?.engine_rss_peak;
      return {
        name: name(e),
        main: p != null ? `${Math.round(p * 100)} %` : `${arrival(e.slot).toFixed(1)} s`,
        detail: [p != null ? `${arrival(e.slot).toFixed(1)} s` : null, e.metrics?.tok_s ? `${e.metrics.tok_s.toFixed(1)} tok/s` : null, mem ? gb(mem) : null].filter(Boolean).join(" · "),
      };
    }),
  };
}

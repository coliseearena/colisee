// Moteur de la course : à partir des timelines enregistrées, l'état de chaque colonne à l'instant T.
// En relais, les modèles ont couru l'un après l'autre : on rejoue chaque timeline depuis son propre
// départ, toutes en même temps, à vitesse réelle. Les débits affichés sont ceux mesurés.

import type { Entry, TimelineItem } from "./api";

export interface Lane {
  slot: string;
  model: string;
  content: string;
  reasoning: string;
  tokens: number;
  rate: number; // tok/s instantané (fenêtre glissante)
  loading: boolean; // pas encore de premier token
  finished: boolean;
  finishMs: number; // instant d'arrivée (dernier token), dans le temps de la course
  elapsedMs: number; // chrono affiché
  offsetMs: number;
}

const WINDOW_MS = 1000;

export function laneOffset(e: Entry, alignFirstToken: boolean): number {
  const tl = e.timeline ?? [];
  return alignFirstToken && tl.length ? tl[0][0] : 0;
}

export function finishTime(e: Entry, alignFirstToken: boolean): number {
  const tl = e.timeline ?? [];
  if (!tl.length) return Infinity;
  return tl[tl.length - 1][0] - laneOffset(e, alignFirstToken);
}

export function raceDuration(entries: Entry[], align: boolean): number {
  const ends = entries.map((e) => finishTime(e, align)).filter(Number.isFinite);
  return ends.length ? Math.max(...ends) : 0;
}

/** Le gagnant de la course : premier arrivé parmi les participants terminés. */
export function winner(entries: Entry[], align: boolean): string | null {
  let best: string | null = null;
  let bestT = Infinity;
  for (const e of entries) {
    if (e.status !== "termine") continue;
    const t = finishTime(e, align);
    if (t < bestT) {
      bestT = t;
      best = e.slot;
    }
  }
  return best;
}

export function laneAt(e: Entry, T: number, align: boolean): Lane {
  const tl: TimelineItem[] = e.timeline ?? [];
  const off = laneOffset(e, align);
  let content = "";
  let reasoning = "";
  let n = 0;
  let recent = 0;
  for (const [t, kind, text] of tl) {
    const rt = t - off;
    if (rt > T) break;
    n++;
    if (kind === "content") content += text;
    else reasoning += text;
    if (rt > T - WINDOW_MS) recent++;
  }
  const end = finishTime(e, align);
  const finished = e.status === "termine" ? T >= end : false;
  const firstT = tl.length ? tl[0][0] - off : Infinity;
  return {
    slot: e.slot,
    model: e.model,
    content,
    reasoning,
    tokens: n,
    rate:
      finished || !n || !Number.isFinite(firstT)
        ? 0
        : (recent * 1000) / Math.min(WINDOW_MS, Math.max(T - firstT, 1)),
    loading: T < firstT,
    finished,
    finishMs: end,
    elapsedMs: Math.min(T, Number.isFinite(end) ? end : T),
    offsetMs: off,
  };
}

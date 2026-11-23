// Client de l'API du moteur Colisée (même origine ; en dev, Vite proxifie /v1).

export type TimelineItem = [t: number, kind: "content" | "reasoning", text: string];

export interface Metrics {
  ttft_s: number | null;
  total_s: number;
  gen_s: number | null;
  tokens: number;
  tokens_source: string;
  tok_s: number | null;
  load_s: number | null;
  prompt_tokens: number | null;
  server_tok_s: number | null;
  finish_reason: string | null;
}

export interface Placement {
  mode: "gpu" | "partiel" | "cpu";
  size: number;
  size_vram: number;
  spills_to_ram: boolean;
}

export interface Hardware {
  engine_rss_peak: number | null;
  vram_peak: number | null;
  gpu_dedicated: boolean;
  cpu_avg_pct: number | null;
  placement: Placement | null;
}

export interface Entry {
  slot: string;
  model: string;
  status: string;
  text: string | null;
  reasoning: string | null;
  metrics: Metrics | null;
  hardware: Hardware | null;
  timeline?: TimelineItem[];
  error: string | null;
  score?: number | null;
  score_detail?: { details: { ok: boolean; check: string; info: string }[]; sandbox?: string } | null;
}

export interface MachineProfile {
  id: string;
  cpu: string;
  ram_total: number;
  vram_total: number;
  dedicated_gpu: boolean;
  gpus: { name: string; integrated: boolean }[];
}

export interface Verdict {
  status: "en_attente" | "en_cours" | "termine" | "erreur";
  judge: string | null;
  outcome: "gagnant" | "egalite" | "tous_mauvais" | null;
  winner_slot: string | null;
  scores: Record<string, number> | null;
  points?: Record<string, number> | null;
  reason: string | null;
  conflict: boolean;
  error: string | null;
}

export interface Vote {
  outcome: "gagnant" | "egalite" | "tous_mauvais" | "delegue";
  winner_slot: string | null;
  category: string;
}

export interface RevealItem {
  slot: string;
  model: string;
  delta: number;
  elo: number | null;
}

export interface PackSummary {
  id: string;
  titre: string;
  description: string;
  categorie: string;
  epreuves: number;
  juges: string[];
}

export interface PackRunRow {
  model: string;
  score: number | null;
  points: number;
  graded: number;
  perfect: number;
  wins: number;
  tok_s_avg: number | null;
  arrival_avg: number | null;
}

export interface PackRun {
  id: string;
  pack: string;
  titre: string;
  models: string[];
  created_at: number;
  total: number;
  done: number;
  status: string;
  machine?: MachineProfile | null;
  ranking: PackRunRow[];
  epreuves: {
    fight_id: string;
    epreuve: string;
    prompt: string;
    status: string;
    juge: string | null;
    winner: string | null;
    cells: Record<string, { status: string; score: number | null; details: { ok: boolean; check: string; info: string }[] }>;
  }[];
}

export interface Fight {
  id: string;
  epreuve?: string | null;
  pack_run_id?: string | null;
  juge?: { type: string } | null;
  category: string;
  vote?: Vote | null;
  reveal?: RevealItem[];
  verdict?: Verdict | null;
  verdict_reveal?: RevealItem[];
  prompt: string;
  status: string;
  mode: string | null;
  mode_reason: string | null;
  options: { temperature: number; seed: number; max_tokens: number; think: boolean | null };
  entries: Entry[];
  machine?: MachineProfile | null;
  created_at: number;
}

export interface FightSummary {
  id: string;
  prompt: string;
  status: string;
  mode: string | null;
  models: string;
  created_at: number;
  category: string;
  vote: string | null;
}

export interface RankRow {
  rank: number;
  model: string;
  elo: number;
  duels: number;
  wins: number;
  losses: number;
  ties: number;
  bad: number;
  params_b: number | null;
  expected_rank: number | null;
  tok_s_avg?: number;
  arrival_avg?: number;
  runs?: number;
}

export interface Duel {
  fight_id: string;
  prompt: string;
  category: string;
  outcome: string;
  winner: string | null;
  models: string[];
  deltas: Record<string, number>;
  created_at: number;
}

export const CATEGORIES: { id: string; label: string }[] = [
  { id: "general", label: "Général" },
  { id: "code", label: "Code" },
  { id: "resume", label: "Résumé" },
  { id: "francais", label: "Français" },
  { id: "outils", label: "Outils" },
];

export interface ModelInfo {
  ref: string;
  name: string;
  backend: string;
  parameter_size: string | null;
  quantization: string | null;
  size_bytes: number | null;
}

async function json<T>(r: Response): Promise<T> {
  if (!r.ok) {
    const body = await r.json().catch(() => ({}));
    throw new Error(body.detail ? String(body.detail) : `${r.status} ${r.statusText}`);
  }
  return r.json() as Promise<T>;
}

export interface Version {
  version: string;
  link: string;
  demo: boolean;
}

let versionCache: Promise<Version> | null = null;
export function getVersion(): Promise<Version> {
  versionCache ??= fetch("/v1/version").then((r) => r.json() as Promise<Version>);
  return versionCache;
}

export function machineLine(m?: MachineProfile | null): string {
  if (!m) return "";
  const gpu = m.dedicated_gpu ? `${gb(m.vram_total)} VRAM` : "sans GPU dédié";
  return `${m.cpu.replace(/ with .*$/, "")} · ${gb(m.ram_total)} RAM · ${gpu}`;
}

export const api = {
  models: () => fetch("/v1/models").then((r) => json<{ models: ModelInfo[] }>(r)),
  machine: () => fetch("/v1/machine").then((r) => json<MachineProfile>(r)),
  fights: () => fetch("/v1/fights?limit=12").then((r) => json<FightSummary[]>(r)),
  fight: (id: string) => fetch(`/v1/fights/${id}?timeline=true`).then((r) => json<Fight>(r)),
  create: (body: object) =>
    fetch("/v1/fights", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(body),
    }).then((r) => json<{ id: string }>(r)),
  cancel: (id: string) => fetch(`/v1/fights/${id}/cancel`, { method: "POST" }),
  vote: (id: string, body: { outcome: string; slot?: string; category: string }) =>
    fetch(`/v1/fights/${id}/vote`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(body),
    }).then((r) => json<{ vote: Vote; reveal: RevealItem[] }>(r)),
  unvote: (id: string) => fetch(`/v1/fights/${id}/vote`, { method: "DELETE" }),
  elo: (category: string, source: string) =>
    fetch(`/v1/elo?category=${category}&source=${source}`).then((r) => json<{ ranking: RankRow[] }>(r)),
  packs: () => fetch("/v1/packs").then((r) => json<{ packs: PackSummary[]; errors: string[] }>(r)),
  runPack: (id: string, models: string[]) =>
    fetch(`/v1/packs/${id}/run`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ models }),
    }).then((r) => json<{ id: string }>(r)),
  packRuns: () => fetch("/v1/pack-runs").then((r) => json<PackRun[]>(r)),
  packRun: (id: string) => fetch(`/v1/pack-runs/${id}`).then((r) => json<PackRun>(r)),
  duels: (source: string) => fetch(`/v1/duels?limit=50&source=${source}`).then((r) => json<Duel[]>(r)),
};

export const FINAL = new Set(["termine", "annule", "erreur", "interrompu"]);

export function gb(bytes: number | null | undefined): string {
  return bytes == null ? "—" : `${(bytes / 1024 ** 3).toFixed(1)} Go`;
}

/** Ordre d'affichage mélangé, stable pour un combat donné (graine = identifiant). */
export function shuffledOrder(id: string, n: number): number[] {
  let h = 2166136261;
  for (const c of id) h = Math.imul(h ^ c.charCodeAt(0), 16777619) >>> 0;
  const order = Array.from({ length: n }, (_, i) => i);
  for (let i = n - 1; i > 0; i--) {
    h = Math.imul(h ^ (h >>> 15), 2246822507) >>> 0;
    const j = h % (i + 1);
    [order[i], order[j]] = [order[j], order[i]];
  }
  return order;
}

export function shortModel(ref: string): string {
  return ref.split("/").slice(1).join("/") || ref;
}

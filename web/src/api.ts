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
}

export interface MachineProfile {
  id: string;
  cpu: string;
  ram_total: number;
  vram_total: number;
  dedicated_gpu: boolean;
  gpus: { name: string; integrated: boolean }[];
}

export interface Fight {
  id: string;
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
}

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
};

export const FINAL = new Set(["termine", "annule", "erreur", "interrompu"]);

export function gb(bytes: number | null | undefined): string {
  return bytes == null ? "—" : `${(bytes / 1024 ** 3).toFixed(1)} Go`;
}

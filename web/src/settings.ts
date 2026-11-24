// Fight settings remembered between visits (identical for every model of a fight).
export interface FightSettings {
  temperature: number;
  seed: number;
  max_tokens: number;
  top_k: number | null;
  top_p: number | null;
  repeat_penalty: number | null;
  num_ctx: number | null;
  noThink: boolean;
  mode: "auto" | "relay" | "parallel";
}

export const DEFAULTS: FightSettings = {
  temperature: 0,
  seed: 42,
  max_tokens: 400,
  top_k: null,
  top_p: null,
  repeat_penalty: null,
  num_ctx: null,
  noThink: true,
  mode: "auto",
};

const KEY = "colisee.settings";
export const MAX_MODELS = 6;

export function loadSettings(): FightSettings {
  try {
    return { ...DEFAULTS, ...JSON.parse(localStorage.getItem(KEY) ?? "{}") };
  } catch {
    return DEFAULTS;
  }
}

export function saveSettings(s: FightSettings) {
  localStorage.setItem(KEY, JSON.stringify(s));
}

/** Request body fields for /v1/fights. */
export function toRequest(s: FightSettings) {
  return {
    temperature: s.temperature,
    seed: s.seed,
    max_tokens: s.max_tokens,
    top_k: s.top_k,
    top_p: s.top_p,
    repeat_penalty: s.repeat_penalty,
    num_ctx: s.num_ctx,
    think: s.noThink ? false : null,
    mode: s.mode,
  };
}

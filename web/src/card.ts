import { tr } from "./i18n";
// Carte de résultat à partager (PNG 1200×675, format des aperçus de réseaux sociaux).
// Dessinée dans le navigateur : podium, chiffres, profil machine, lien du projet.

export interface CardRow {
  name: string;
  main: string; // ex. « 100 % » ou « 1,6 s »
  detail: string; // ex. « 35,9 tok/s · 4,1 Go »
}

export interface CardData {
  kicker: string; // « Combat » / « Pack Code Python »
  title: string; // le prompt ou le titre du pack
  podium: CardRow[]; // 1er, 2e, 3e… (4 max affichés)
  machine: string; // « Ryzen 7 6800H · 32 Go RAM · sans GPU dédié »
  footer: string; // lien du projet
  verdict?: string; // « Choix de Colisée : … »
}

const W = 1200;
const H = 675;
// Couleurs reprises du thème courant (clair, sombre ou personnalisé) au moment du dessin.
const C = { fond: "", carte: "", encre: "", sourd: "", ligne: "", brique: "", or: "", argent: "", bronze: "" };
function readTheme() {
  const css = getComputedStyle(document.documentElement);
  const v = (name: string, fb: string) => css.getPropertyValue(name).trim() || fb;
  const dark = document.documentElement.dataset.theme === "dark";
  Object.assign(C, {
    fond: v("--c-bg", "#f6f7f9"),
    carte: v("--c-surface", "#ffffff"),
    encre: v("--c-fg", "#111827"),
    sourd: v("--c-muted", "#6b7280"),
    ligne: v("--c-line", "#e3e6eb"),
    brique: v("--c-accent", "#c2410c"),
    or: v("--c-gold", "#b7791f"),
    argent: dark ? "#c9c3bb" : "#6b7280",
    bronze: dark ? "#c28a5a" : "#9a5b2b",
  });
}
const SANS = '"Inter Variable", Inter, system-ui, -apple-system, "Segoe UI", sans-serif';
const MONO = '"JetBrains Mono Variable", "JetBrains Mono", ui-monospace, Menlo, monospace';

function fit(ctx: CanvasRenderingContext2D, text: string, max: number): string {
  if (ctx.measureText(text).width <= max) return text;
  let t = text;
  while (t.length > 1 && ctx.measureText(`${t}…`).width > max) t = t.slice(0, -1);
  return `${t}…`;
}

/** Écrit `text` à la plus grande taille (≤ `size`) qui tient dans `max`, sans le couper si possible. */
function fitFont(ctx: CanvasRenderingContext2D, text: string, max: number, size: number, weight: string, family: string, min = 15): string {
  for (let s = size; s >= min; s--) {
    ctx.font = `${weight} ${s}px ${family}`;
    if (ctx.measureText(text).width <= max) return text;
  }
  return fit(ctx, text, max);
}

function crest(ctx: CanvasRenderingContext2D, x: number, y: number, s: number) {
  const k = s / 64;
  ctx.save();
  ctx.translate(x, y);
  ctx.scale(k, k);
  ctx.fillStyle = C.brique;
  ctx.beginPath();
  ctx.roundRect(0, 0, 64, 64, 12);
  ctx.fill();
  ctx.fillStyle = C.carte;
  ctx.fillRect(10, 46, 44, 6);
  ctx.fillRect(12, 24, 40, 4);
  for (const cx of [14, 25, 36]) ctx.fillRect(cx, 28, 6, 18);
  ctx.fillRect(47, 28, 4, 18);
  ctx.strokeStyle = C.or;
  ctx.lineWidth = 3;
  ctx.lineCap = "round";
  ctx.beginPath();
  ctx.moveTo(20, 12);
  ctx.bezierCurveTo(24, 18, 40, 18, 44, 12);
  ctx.stroke();
  ctx.restore();
}

function crown(ctx: CanvasRenderingContext2D, x: number, y: number, w: number) {
  const k = w / 64;
  ctx.save();
  ctx.translate(x, y);
  ctx.scale(k, k);
  ctx.fillStyle = C.or;
  ctx.beginPath();
  ctx.moveTo(6, 34);
  ctx.lineTo(10, 10);
  ctx.lineTo(22, 22);
  ctx.lineTo(32, 4);
  ctx.lineTo(42, 22);
  ctx.lineTo(54, 10);
  ctx.lineTo(58, 34);
  ctx.closePath();
  ctx.fill();
  ctx.fillStyle = "#b8932f";
  ctx.fillRect(6, 32, 52, 6);
  ctx.restore();
}

export function drawCard(canvas: HTMLCanvasElement, d: CardData): void {
  readTheme();
  canvas.width = W;
  canvas.height = H;
  const ctx = canvas.getContext("2d")!;
  ctx.fillStyle = C.fond;
  ctx.fillRect(0, 0, W, H);
  // halo discret derrière le podium
  const g = ctx.createRadialGradient(W * 0.5, H * 0.72, 40, W * 0.5, H * 0.72, 520);
  g.addColorStop(0, "rgba(216,181,90,0.12)");
  g.addColorStop(1, "rgba(216,181,90,0)");
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, W, H);

  // en-tête
  crest(ctx, 56, 44, 56);
  ctx.fillStyle = C.encre;
  ctx.font = `650 40px ${SANS}`;
  ctx.textBaseline = "alphabetic";
  ctx.fillText("Colisée", 128, 82);
  ctx.fillStyle = C.brique;
  ctx.font = `600 18px ${SANS}`;
  ctx.fillText(tr("The arena for local models", "L'arène des modèles locaux"), 130, 106);
  ctx.textAlign = "right";
  ctx.fillStyle = C.sourd;
  ctx.font = `500 15px ${MONO}`;
  ctx.fillText(d.kicker.toUpperCase(), W - 56, 74);
  ctx.textAlign = "left";

  // titre (prompt ou pack), 2 lignes max
  ctx.fillStyle = C.encre;
  ctx.font = `600 28px ${SANS}`;
  const words = `« ${d.title} »`.split(" ");
  const lines: string[] = [];
  let cur = "";
  for (const w of words) {
    const next = cur ? `${cur} ${w}` : w;
    if (ctx.measureText(next).width > W - 112 && cur) {
      lines.push(cur);
      cur = w;
    } else cur = next;
  }
  if (cur) lines.push(cur);
  lines.slice(0, 2).forEach((l, i) => {
    const t = i === 1 && lines.length > 2 ? fit(ctx, `${l} ${lines.slice(2).join(" ")}`, W - 112) : l;
    ctx.fillText(t, 56, 168 + i * 38);
  });

  // podium : 2e – 1er – 3e (+ 4e en petit)
  const ranks = d.podium.slice(0, 3);
  const order = [1, 0, 2].filter((i) => i < ranks.length);
  const colW = 300;
  const base = 560;
  const heights = [170, 120, 90];
  const medal = [C.or, C.argent, C.bronze];
  const x0 = (W - order.length * colW - (order.length - 1) * 24) / 2;
  order.forEach((ri, k) => {
    const r = ranks[ri];
    const x = x0 + k * (colW + 24);
    const h = heights[ri];
    ctx.fillStyle = C.carte;
    ctx.strokeStyle = ri === 0 ? C.or : C.ligne;
    ctx.lineWidth = ri === 0 ? 3 : 1.5;
    ctx.beginPath();
    ctx.roundRect(x, base - h, colW, h, 12);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = medal[ri];
    ctx.font = `700 34px ${SANS}`;
    ctx.fillText(`${ri + 1}`, x + 20, base - h + 46);
    ctx.fillStyle = C.encre;
    ctx.fillText(fitFont(ctx, r.name, colW - 74, 24, "800", SANS), x + 58, base - h + 44);
    ctx.fillStyle = medal[ri];
    ctx.font = `700 30px ${MONO}`;
    if (h >= 110) ctx.fillText(fit(ctx, r.main, colW - 40), x + 20, base - h + 92);
    ctx.fillStyle = C.sourd;
    ctx.font = `500 15px ${MONO}`;
    ctx.fillText(fit(ctx, h >= 110 ? r.detail : `${r.main} · ${r.detail}`, colW - 40), x + 20, base - h + (h >= 110 ? 122 : 74));
    if (ri === 0) crown(ctx, x + colW / 2 - 34, base - h - 52, 68);
  });
  if (d.podium[3]) {
    ctx.fillStyle = C.sourd;
    ctx.font = `500 15px ${MONO}`;
    ctx.textAlign = "center";
    ctx.fillText(fit(ctx, `${tr("4th", "4e")} ${d.podium[3].name} · ${d.podium[3].main}`, 600), W / 2, base + 28);
    ctx.textAlign = "left";
  }

  // pied : verdict, machine, lien
  ctx.fillStyle = C.ligne;
  ctx.fillRect(56, 604, W - 112, 1);
  ctx.font = `500 16px ${MONO}`;
  ctx.fillStyle = C.sourd;
  ctx.fillText(fit(ctx, d.machine, 760), 56, 640);
  ctx.textAlign = "right";
  ctx.fillStyle = C.brique;
  ctx.font = `700 18px ${SANS}`;
  ctx.fillText(d.footer, W - 56, 640);
  ctx.textAlign = "left";
  if (d.verdict) {
    ctx.fillStyle = C.or;
    ctx.font = `600 17px ${SANS}`;
    ctx.fillText(fit(ctx, d.verdict, W - 112), 56, 250);
  }
}

export async function cardBlob(d: CardData): Promise<Blob> {
  const c = document.createElement("canvas");
  drawCard(c, d);
  return new Promise((ok, ko) => c.toBlob((b) => (b ? ok(b) : ko(new Error("PNG impossible"))), "image/png"));
}

export async function downloadCard(d: CardData, filename: string): Promise<void> {
  const blob = await cardBlob(d);
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

export async function copyCard(d: CardData): Promise<boolean> {
  try {
    const blob = await cardBlob(d);
    await navigator.clipboard.write([new ClipboardItem({ "image/png": blob })]);
    return true;
  } catch {
    return false;
  }
}

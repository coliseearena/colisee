import { useState } from "react";
import { getVersion } from "./api";
import { copyCard, downloadCard, type CardData } from "./card";

/** Boutons « Télécharger la carte » et « Copier » ; `build` assemble les données au clic. */
export default function ShareCard({ build, filename }: { build: () => Omit<CardData, "footer">; filename: string }) {
  const [msg, setMsg] = useState<string | null>(null);
  const withFooter = async (): Promise<CardData> => {
    const v = await getVersion();
    return { ...build(), footer: v.link || "Colisée · open source, 100 % local" };
  };
  const flash = (m: string) => {
    setMsg(m);
    setTimeout(() => setMsg(null), 1800);
  };
  return (
    <span className="inline-flex items-center gap-2">
      <button
        type="button"
        onClick={async () => downloadCard(await withFooter(), filename)}
        className="rounded-md bg-or px-3 py-1.5 text-sm font-bold text-fond hover:opacity-90"
      >
        Télécharger la carte
      </button>
      <button
        type="button"
        onClick={async () => flash((await copyCard(await withFooter())) ? "image copiée ✓" : "copie impossible ici")}
        className="rounded-md border border-ligne px-3 py-1.5 text-sm hover:border-sourd"
      >
        {msg ?? "Copier l'image"}
      </button>
    </span>
  );
}

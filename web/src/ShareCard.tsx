import { useState } from "react";
import { getVersion } from "./api";
import { copyCard, downloadCard, type CardData } from "./card";
import { tr, useT } from "./i18n";
import { Button } from "./ui";

/** « Download the card » and « Copy image » buttons; `build` assembles the data on click. */
export default function ShareCard({ build, filename }: { build: () => Omit<CardData, "footer">; filename: string }) {
  const t = useT();
  const [msg, setMsg] = useState<string | null>(null);
  const withFooter = async (): Promise<CardData> => {
    const v = await getVersion();
    return { ...build(), footer: v.link || tr("Colisée · open source, 100 % local", "Colisée · open source, 100 % local") };
  };
  const flash = (m: string) => {
    setMsg(m);
    setTimeout(() => setMsg(null), 1800);
  };
  return (
    <span className="inline-flex flex-wrap items-center gap-2">
      <Button size="sm" variant="primary" onClick={async () => downloadCard(await withFooter(), filename)}>
        {t("Download card", "Télécharger la carte")}
      </Button>
      <Button size="sm" onClick={async () => flash((await copyCard(await withFooter())) ? t("image copied ✓", "image copiée ✓") : t("copy not available here", "copie impossible ici"))}>
        {msg ?? t("Copy image", "Copier l'image")}
      </Button>
    </span>
  );
}

import { useEffect, useState } from "react";
import { api, gb, getVersion, req, type Backend, type LibraryModel } from "./api";
import { CATEGORY, lbl, useLang, useT } from "./i18n";
import { Badge, Button, Card, PageHeader, SectionTitle, TableWrap } from "./ui";

interface Progress {
  status: string;
  total?: number;
  completed?: number;
}

const USAGE: Record<string, string> = { code: "code", resume: "resume", francais: "francais", outils: "outils", general: "general" };

export default function Models() {
  const t = useT();
  const { lang } = useLang();
  const [backends, setBackends] = useState<Backend[] | null>(null);
  const [library, setLibrary] = useState<LibraryModel[]>([]);
  const [name, setName] = useState("");
  const [pulling, setPulling] = useState<string | null>(null);
  const [progress, setProgress] = useState<Progress | null>(null);
  const [msg, setMsg] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  const [confirm, setConfirm] = useState<{ backend: string; name: string } | null>(null);
  const [demo, setDemo] = useState(false);

  const refresh = () => api.backends().then((d) => setBackends(d.backends)).catch((e) => setMsg({ tone: "bad", text: String(e.message ?? e) }));
  useEffect(() => {
    refresh();
    api.library().then(setLibrary).catch(() => {});
    getVersion().then((v) => setDemo(v.demo)).catch(() => {});
  }, []);

  const ollama = backends?.find((b) => b.kind === "ollama" && b.online);
  const installed = new Set(backends?.flatMap((b) => (b.models ?? []).map((m) => m.name)) ?? []);

  async function pull(model: string) {
    if (!ollama || !model.trim()) return;
    setPulling(model);
    setProgress({ status: t("starting…", "démarrage…") });
    setMsg(null);
    try {
      const r = await req("/v1/models/pull", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ backend: ollama.name, name: model.trim() }),
      });
      if (!r.ok || !r.body) throw new Error((await r.json().catch(() => ({}))).detail ?? r.statusText);
      const reader = r.body.getReader();
      const dec = new TextDecoder();
      let buf = "";
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        const blocks = buf.split("\n\n");
        buf = blocks.pop() ?? "";
        for (const b of blocks) {
          const ev = b.match(/^event: (.*)$/m)?.[1];
          const data = JSON.parse(b.match(/^data: (.*)$/m)?.[1] ?? "{}");
          if (ev === "progress") setProgress(data);
          if (ev === "error") throw new Error(data.message);
          if (ev === "done") setMsg({ tone: "ok", text: t(`${model} is ready.`, `${model} est prêt.`) });
        }
      }
      setName("");
      refresh();
    } catch (e) {
      setMsg({ tone: "bad", text: e instanceof Error ? e.message : String(e) });
    } finally {
      setPulling(null);
      setProgress(null);
    }
  }

  async function remove() {
    if (!confirm) return;
    try {
      await api.deleteModel(confirm.backend, confirm.name);
      setMsg({ tone: "ok", text: t(`${confirm.name} deleted.`, `${confirm.name} supprimé.`) });
      refresh();
    } catch (e) {
      setMsg({ tone: "bad", text: e instanceof Error ? e.message : String(e) });
    }
    setConfirm(null);
  }

  const pct = progress?.total ? Math.round(((progress.completed ?? 0) / progress.total) * 100) : null;

  return (
    <div className="flex flex-col gap-8">
      <PageHeader
        title={t("Models", "Modèles")}
        subtitle={t(
          "Engines Colisée found, the models they serve, and new ones to download (Ollama).",
          "Les moteurs trouvés par Colisée, leurs modèles, et de nouveaux modèles à télécharger (Ollama).",
        )}
      />

      {msg && (
        <p className={`rounded-lg border px-4 py-2.5 text-sm ${msg.tone === "ok" ? "border-ok/30 bg-ok/10 text-ok" : "border-bad/30 bg-bad/10 text-bad"}`}>{msg.text}</p>
      )}

      {!demo && (
        <Card className="p-4 sm:p-6">
          <SectionTitle>{t("Download a model", "Télécharger un modèle")}</SectionTitle>
          {ollama ? (
            <>
              <form
                className="flex flex-col gap-2 sm:flex-row"
                onSubmit={(e) => {
                  e.preventDefault();
                  pull(name);
                }}
              >
                <input
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="qwen3:8b, gemma3:4b, llama3.1:8b…"
                  disabled={!!pulling}
                  className="h-10 flex-1 rounded-lg border border-line bg-bg px-3 font-mono text-sm outline-none focus:border-accent focus:ring-2 focus:ring-accent/20"
                />
                <Button variant="primary" type="submit" disabled={!name.trim() || !!pulling}>
                  {t("Download", "Télécharger")}
                </Button>
              </form>
              <p className="mt-2 text-xs text-muted">
                {t("Any tag from ", "N'importe quelle étiquette de ")}
                <a className="text-accent hover:underline" href="https://ollama.com/library" target="_blank" rel="noreferrer">
                  ollama.com/library
                </a>
                {t(". Downloads go through your Ollama, on this machine.", ". Le téléchargement passe par ton Ollama, sur cette machine.")}
              </p>
              {pulling && (
                <div className="mt-4">
                  <div className="flex justify-between text-sm">
                    <span className="font-mono">{pulling}</span>
                    <span className="text-muted">
                      {progress?.status}
                      {pct != null ? ` · ${pct} %` : ""}
                    </span>
                  </div>
                  <div className="mt-2 h-2 overflow-hidden rounded-full bg-surface2">
                    <div className={`h-full bg-accent transition-[width] duration-300 ${pct == null ? "w-1/3 animate-pulse" : ""}`} style={pct != null ? { width: `${pct}%` } : undefined} />
                  </div>
                  {progress?.total ? (
                    <p className="mt-1 text-right font-mono text-xs text-muted">
                      {gb(progress.completed ?? 0)} / {gb(progress.total)}
                    </p>
                  ) : null}
                </div>
              )}
              <p className="mb-2 mt-5 text-xs font-medium text-muted">{t("Suggestions", "Suggestions")}</p>
              <div className="flex flex-wrap gap-2">
                {library
                  .filter((m) => !installed.has(m.tag))
                  .map((m) => (
                    <button
                      key={m.tag}
                      type="button"
                      disabled={!!pulling}
                      onClick={() => setName(m.tag)}
                      className="rounded-lg border border-line px-2.5 py-1.5 text-left text-xs hover:border-accent disabled:opacity-40"
                      title={m.usages.map((u) => lbl(CATEGORY, USAGE[u] ?? u, lang)).join(", ")}
                    >
                      <span className="font-mono font-medium">{m.tag}</span>
                      <span className="ml-1.5 text-muted">{m.params_b}B</span>
                    </button>
                  ))}
              </div>
              <p className="mt-2 text-xs text-muted">
                {t("The Advice page tells you which ones fit your memory, and how fast they should run.", "La page Conseil te dit lesquels tiennent dans ta mémoire, et à quelle vitesse.")}
              </p>
            </>
          ) : (
            <p className="text-sm text-muted">
              {t(
                "Downloading needs an Ollama engine. LM Studio, llama.cpp or vLLM models are managed in those tools.",
                "Le téléchargement demande un moteur Ollama. Les modèles LM Studio, llama.cpp ou vLLM se gèrent dans ces outils.",
              )}
            </p>
          )}
        </Card>
      )}

      {backends?.map((b) => (
        <section key={b.name}>
          <SectionTitle
            action={<Badge tone={b.online ? "ok" : "neutral"}>{b.online ? t("online", "en ligne") : t("offline", "hors ligne")}</Badge>}
          >
            {b.name} <span className="ml-1 font-mono text-xs font-normal text-muted">{b.kind} · {b.url}</span>
          </SectionTitle>
          {b.online && (b.models ?? []).length > 0 && (
            <TableWrap>
              <table className="w-full min-w-[560px] text-left text-sm">
                <thead className="text-xs text-muted">
                  <tr className="border-b border-line">
                    <th className="py-2 pr-3 font-medium">{t("Model", "Modèle")}</th>
                    <th className="px-3 py-2 font-medium">{t("Parameters", "Paramètres")}</th>
                    <th className="px-3 py-2 font-medium">Quantization</th>
                    <th className="px-3 py-2 text-right font-medium">{t("Size", "Taille")}</th>
                    <th className="py-2 pl-3" />
                  </tr>
                </thead>
                <tbody>
                  {(b.models ?? []).map((m) => (
                    <tr key={m.ref} className="border-b border-line last:border-0">
                      <td className="py-2.5 pr-3 font-medium">{m.name}</td>
                      <td className="px-3 py-2.5 font-mono text-muted">{m.parameter_size ?? "—"}</td>
                      <td className="px-3 py-2.5 font-mono text-muted">{m.quantization ?? "—"}</td>
                      <td className="px-3 py-2.5 text-right font-mono tabular">{gb(m.size_bytes)}</td>
                      <td className="py-2.5 pl-3 text-right">
                        {b.kind === "ollama" && !demo && (
                          <Button size="sm" variant="ghost" onClick={() => setConfirm({ backend: b.name, name: m.name })}>
                            {t("Delete", "Supprimer")}
                          </Button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </TableWrap>
          )}
          {!b.online && (
            <p className="text-sm text-muted">{t("Not reachable. Start it, or set COLISEE_BACKENDS / OLLAMA_HOST.", "Injoignable. Démarre-le, ou règle COLISEE_BACKENDS / OLLAMA_HOST.")}</p>
          )}
        </section>
      ))}

      {confirm && <ConfirmDelete name={confirm.name} onCancel={() => setConfirm(null)} onConfirm={remove} />}
    </div>
  );
}

function ConfirmDelete({ name, onCancel, onConfirm }: { name: string; onCancel: () => void; onConfirm: () => void }) {
  const t = useT();
  const [typed, setTyped] = useState("");
  return (
    <div className="fixed inset-0 z-50 grid place-content-center bg-black/40 p-4" role="dialog" aria-modal="true">
      <Card className="w-full max-w-md p-5">
        <h3 className="text-lg font-semibold">{t("Delete this model?", "Supprimer ce modèle ?")}</h3>
        <p className="mt-2 text-sm text-muted">
          {t(
            "It is removed from Ollama and its disk space freed. Your fights and results stay. To use it again you will have to download it again.",
            "Il est retiré d'Ollama et son espace disque libéré. Tes combats et résultats restent. Pour le réutiliser, il faudra le retélécharger.",
          )}
        </p>
        <p className="mt-3 text-sm">
          {t("Type ", "Tape ")}
          <code className="font-mono font-semibold">{name}</code>
          {t(" to confirm:", " pour confirmer :")}
        </p>
        <input
          autoFocus
          value={typed}
          onChange={(e) => setTyped(e.target.value)}
          className="mt-2 h-10 w-full rounded-lg border border-line bg-bg px-3 font-mono text-sm outline-none focus:border-bad"
        />
        <div className="mt-4 flex justify-end gap-2">
          <Button onClick={onCancel}>{t("Cancel", "Annuler")}</Button>
          <Button variant="danger" disabled={typed !== name} onClick={onConfirm}>
            {t("Delete", "Supprimer")}
          </Button>
        </div>
      </Card>
    </div>
  );
}

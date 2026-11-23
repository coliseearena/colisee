import { useEffect, useState } from "react";

// Écran d'attente : l'arène arrive à l'étape 5. Ici on vérifie seulement que le moteur répond.
export default function App() {
  const [version, setVersion] = useState<string | null>(null);

  useEffect(() => {
    fetch("/v1/version")
      .then((r) => r.json())
      .then((d: { version: string }) => setVersion(d.version))
      .catch(() => setVersion(null));
  }, []);

  return (
    <main className="min-h-screen bg-sable text-pierre flex flex-col items-center justify-center gap-4 p-8">
      <h1 className="text-6xl font-extrabold tracking-tight">Colisée</h1>
      <p className="text-xl text-brique font-semibold">L'arène des modèles locaux</p>
      <p className="font-mono text-sm text-or">
        {version ? `moteur v${version} en ligne` : "moteur injoignable"}
      </p>
    </main>
  );
}

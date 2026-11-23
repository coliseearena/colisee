import { useEffect, useState } from "react";
import Advice from "./Advice";
import Arena from "./Arena";
import Home from "./Home";
import PackRunView from "./PackRunView";
import Ranking from "./Ranking";

// Routage par le hash : #/ (accueil) et #/combat/<id> (l'arène).
export default function App() {
  const [hash, setHash] = useState(location.hash || "#/");
  useEffect(() => {
    const on = () => setHash(location.hash || "#/");
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  const go = (h: string) => {
    location.hash = h;
  };
  // Options de démo : #/combat/<id>?x=2&depart=1 (vitesse ×2, départ au 1er token).
  const m = hash.match(/^#\/combat\/([\w-]+)(?:\?(.*))?/);
  if (hash.startsWith("#/classement")) return <Ranking />;
  if (hash.startsWith("#/conseil")) return <Advice />;
  const serie = hash.match(/^#\/serie\/([\w-]+)/);
  if (serie) return <PackRunView key={serie[1]} id={serie[1]} />;
  if (!m) return <Home go={go} />;
  const q = new URLSearchParams(m[2] ?? "");
  const x = Number(q.get("x"));
  return (
    <Arena
      key={m[1]}
      id={m[1]}
      initialSpeed={[1, 2, 4, 8].includes(x) ? x : 1}
      initialAlign={q.get("depart") === "1"}
    />
  );
}

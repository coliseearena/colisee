import { useEffect, useState } from "react";
import Advice from "./Advice";
import Arena from "./Arena";
import Home from "./Home";
import Layout from "./Layout";
import Models from "./Models";
import PackRunView from "./PackRunView";
import Ranking from "./Ranking";

// Routage par le hash : #/ #/combat/<id> #/serie/<id> #/classement #/conseil #/modeles
export default function App() {
  const [hash, setHash] = useState(location.hash || "#/");
  useEffect(() => {
    const on = () => {
      setHash(location.hash || "#/");
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  const go = (h: string) => {
    location.hash = h;
  };

  const fight = hash.match(/^#\/combat\/([\w-]+)(?:\?(.*))?/);
  if (fight) {
    // Options de démo : #/combat/<id>?x=2&depart=1 (vitesse ×2, départ au 1er token).
    const q = new URLSearchParams(fight[2] ?? "");
    const x = Number(q.get("x"));
    return (
      <Layout wide>
        <Arena key={fight[1]} id={fight[1]} initialSpeed={[1, 2, 4, 8].includes(x) ? x : 1} initialAlign={q.get("depart") === "1"} />
      </Layout>
    );
  }
  const serie = hash.match(/^#\/serie\/([\w-]+)/);
  let page = <Home go={go} />;
  if (serie) page = <PackRunView key={serie[1]} id={serie[1]} />;
  else if (hash.startsWith("#/classement")) page = <Ranking />;
  else if (hash.startsWith("#/conseil")) page = <Advice />;
  else if (hash.startsWith("#/modeles")) page = <Models />;
  return <Layout>{page}</Layout>;
}

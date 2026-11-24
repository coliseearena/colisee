"""Classement ELO personnel, recalculé à partir de l'historique des votes (déterministe).

Un vote porte sur un combat de 2 à 4 modèles :
- `gagnant` : le modèle choisi bat chacun des autres (les perdants ne sont pas comparés entre eux) ;
- `egalite` : match nul entre toutes les paires ;
- `tous_mauvais` : compté comme un nul (comme Chatbot Arena), mais gardé à part dans l'historique.

Les mises à jour d'un même vote partent des cotes d'avant le vote : l'ordre des paires
ne compte pas.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, dataclass

BASE = 1000.0
K = 32.0
CATEGORIES = ("general", "code", "resume", "francais", "outils")
CATEGORY_LABELS = {  # anglais ; libellés FR dans i18n.CATEGORY_LABELS
    "general": "General",
    "code": "Code",
    "resume": "Summaries",
    "francais": "French",
    "outils": "Tool calling",
}
OUTCOMES = ("gagnant", "egalite", "tous_mauvais")


@dataclass
class Rating:
    model: str
    elo: float = BASE
    duels: int = 0
    wins: int = 0
    losses: int = 0
    ties: int = 0
    bad: int = 0  # votes « tous mauvais » où il figurait

    def to_dict(self) -> dict:
        d = asdict(self)
        d["elo"] = round(self.elo)
        return d


def expected(ra: float, rb: float) -> float:
    return 1 / (1 + 10 ** ((rb - ra) / 400))


def pairs_for(outcome: str, models: list[str], winner: str | None) -> list[tuple[str, str, float]]:
    """→ [(a, b, score de a)] pour un vote."""
    if outcome == "gagnant":
        if winner not in models:
            raise ValueError("le gagnant doit faire partie du combat")
        return [(winner, m, 1.0) for m in models if m != winner]
    return [(a, b, 0.5) for i, a in enumerate(models) for b in models[i + 1 :]]


def compute(votes: list[dict], category: str | None = None) -> tuple[list[Rating], list[dict]]:
    """`votes` (chronologiques) : {outcome, models, winner, category, …}.

    → (classement trié, deltas par vote : {vote_id, deltas: {modèle: ±points}}).
    """
    ratings: dict[str, Rating] = {}
    history = []

    def r(m: str) -> Rating:
        return ratings.setdefault(m, Rating(m))

    for v in votes:
        if category and category != "tous" and v["category"] != category:
            continue
        models = v["models"]
        before = {m: r(m).elo for m in models}
        delta: dict[str, float] = defaultdict(float)
        for a, b, s in pairs_for(v["outcome"], models, v.get("winner")):
            ea = expected(before[a], before[b])
            delta[a] += K * (s - ea)
            delta[b] += K * ((1 - s) - (1 - ea))
            ra, rb = r(a), r(b)
            ra.duels += 1
            rb.duels += 1
            if s == 1.0:
                ra.wins += 1
                rb.losses += 1
            else:
                ra.ties += 1
                rb.ties += 1
        for m in models:
            r(m).elo += delta[m]
            if v["outcome"] == "tous_mauvais":
                r(m).bad += 1
        history.append({"vote_id": v.get("id"), "deltas": {m: round(delta[m], 1) for m in models}})
    ranking = sorted(ratings.values(), key=lambda x: (-x.elo, -x.wins, x.model))
    return ranking, history


def size_rank(sizes: dict[str, float | None]) -> dict[str, int]:
    """Classement « attendu » : le plus gros modèle devant (référence naïve, à défaut de public)."""
    known = sorted((s, m) for m, s in sizes.items() if s)
    return {m: i + 1 for i, (_, m) in enumerate(reversed(known))}


def params_billions(parameter_size: str | None) -> float | None:
    """« 20.9B » → 20.9 ; « 350M » → 0.35."""
    if not parameter_size:
        return None
    s = parameter_size.strip().upper()
    try:
        if s.endswith("B"):
            return float(s[:-1])
        if s.endswith("M"):
            return float(s[:-1]) / 1000
    except ValueError:
        return None
    return None

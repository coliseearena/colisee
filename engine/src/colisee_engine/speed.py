"""Le choix de Colisée : le plus rapide gagne. Aucun modèle ne note les réponses.

Arrivée = temps entre le premier et le dernier token (chargement exclu : il dépend de ce qui était
déjà en mémoire, pas du modèle). Le premier arrivé bat chacun des autres ; ex æquo exact → égalité.
"""

from __future__ import annotations

SOURCE = "vitesse"


def arrival_s(entry: dict) -> float | None:
    m = entry.get("metrics") or {}
    if entry.get("status") != "termine" or not m:
        return None
    return float(m.get("gen_s") or 0.0)


def speed_verdict(fight: dict) -> dict | None:
    """→ {judge, outcome, winner_slot, scores{slot: secondes}, reason} ou None (< 2 réponses)."""
    times = {e["slot"]: t for e in fight["entries"] if (t := arrival_s(e)) is not None}
    if len(times) < 2:
        return None
    best = min(times.values())
    first = [s for s, t in times.items() if t == best]
    names = {e["slot"]: e["model"].split("/", 1)[-1] for e in fight["entries"]}
    if len(first) > 1:
        outcome, winner = "egalite", None
        reason = f"Ex æquo en {best:.1f} s"
    else:
        outcome, winner = "gagnant", first[0]
        reason = f"{names[winner]} arrive en premier, en {best:.1f} s (chargement exclu)"
    return {
        "judge": SOURCE,
        "outcome": outcome,
        "winner_slot": winner,
        "scores": {s: round(t, 2) for s, t in times.items()},
        "reason": reason,
        "conflict": False,
    }

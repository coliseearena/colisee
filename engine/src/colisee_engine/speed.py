"""Le choix de Colisée. Aucun modèle ne note les réponses.

- Épreuve avec juge automatique (pack) : le meilleur score gagne ; à score égal, le plus rapide.
  Si personne ne marque de point : « tous mauvais ».
- Sinon : le plus rapide gagne. Arrivée = temps entre le premier et le dernier token (chargement
  exclu : il dépend de ce qui était déjà en mémoire, pas du modèle). Ex æquo exact → égalité.
"""

from __future__ import annotations

from colisee_engine.i18n import T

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
    scores = {e["slot"]: e.get("score") for e in fight["entries"] if e["slot"] in times}
    if any(v is not None for v in scores.values()):
        return _score_verdict(fight, times, {s: v or 0.0 for s, v in scores.items()})
    best = min(times.values())
    first = [s for s, t in times.items() if t == best]
    names = {e["slot"]: e["model"].split("/", 1)[-1] for e in fight["entries"]}
    if len(first) > 1:
        outcome, winner = "egalite", None
        reason = T(f"Tie in {best:.1f} s", f"Ex æquo en {best:.1f} s")
    else:
        outcome, winner = "gagnant", first[0]
        reason = T(
            f"{names[winner]} finishes first, in {best:.1f} s (loading excluded)",
            f"{names[winner]} arrive en premier, en {best:.1f} s (chargement exclu)",
        )
    return {
        "judge": SOURCE,
        "outcome": outcome,
        "winner_slot": winner,
        "scores": {s: round(t, 2) for s, t in times.items()},
        "reason": reason,
        "conflict": False,
    }


def _score_verdict(fight: dict, times: dict[str, float], scores: dict[str, float]) -> dict:
    names = {e["slot"]: e["model"].split("/", 1)[-1] for e in fight["entries"]}
    order = sorted(times, key=lambda s: (-scores[s], times[s]))
    best = order[0]
    if scores[best] == 0:
        outcome, winner = "tous_mauvais", None
        reason = T(
            "No answer passes the automatic grader", "Aucune réponse ne passe le juge automatique"
        )
    elif len(order) > 1 and (scores[order[1]], times[order[1]]) == (scores[best], times[best]):
        outcome, winner = "egalite", None
        reason = T(
            f"Tie: {scores[best]:.0%} from the grader, same time",
            f"Ex æquo : {scores[best]:.0%} au juge, même temps",
        )
    else:
        outcome, winner = "gagnant", best
        tied = [s for s in order if scores[s] == scores[best]]
        reason = T(
            f"{names[best]}: {scores[best]:.0%} from the automatic grader",
            f"{names[best]} : {scores[best]:.0%} au juge automatique",
        )
        if len(tied) > 1:
            reason += T(
                f", tie broken on speed ({times[best]:.1f} s)",
                f", départagé à la vitesse ({times[best]:.1f} s)",
            )
    return {
        "judge": "score+vitesse",
        "outcome": outcome,
        "winner_slot": winner,
        "scores": {s: round(t, 2) for s, t in times.items()},
        "points": {s: round(scores[s], 3) for s in times},
        "reason": reason,
        "conflict": False,
    }

"""Le juge de Colisée : un modèle local note les réponses d'un combat, à l'aveugle.

- Les réponses sont présentées anonymes, dans un ordre mélangé propre au juge (contre le biais de
  position), sans la réflexion des modèles : seule la réponse finale compte.
- Sortie JSON contrainte : une note de 0 à 10 par réponse et une phrase de justification.
- Verdict : meilleure note → gagnant ; ex æquo en tête → égalité ;
  toutes les notes ≤ 3 → tous mauvais.
- Juge = `COLISEE_JUDGE` (moteur/modèle), sinon le plus gros modèle installé. S'il participe au
  combat, le verdict est marqué « partie prenante » (il pourrait se favoriser).
- Un juge LLM est moins fiable qu'un test automatique : c'est affiché comme tel.
"""

from __future__ import annotations

import json
import os
import random
import re

from colisee_engine.connectors import Done, GenOptions, Registry

BAD_THRESHOLD = 3
JUDGE_OPTS = GenOptions(temperature=0.0, seed=42, max_tokens=2048, think=False, json=True)

PROMPT = """Tu es le juge impartial d'une arène de modèles de langage.

Consigne donnée aux modèles :
<<<
{task}
>>>

Voici leurs réponses, anonymes et dans un ordre quelconque.

{answers}

Note chaque réponse de 0 à 10 : exactitude, respect strict de la consigne (format, longueur,
langue), utilité. Une réponse vide ou hors sujet vaut 0. Ne favorise ni la longueur ni le style.
Dans la raison, désigne toujours une réponse par « réponse N » (jamais un numéro seul).
Réponds uniquement avec ce JSON :
{{"scores": {{{keys}}}, "raison": "une ou deux phrases en français"}}"""


async def pick_judge(registry: Registry) -> str | None:
    if ref := os.environ.get("COLISEE_JUDGE"):
        return ref
    found = await registry.discover()
    models = [m for m in found["models"] if m.get("size_bytes")]
    return max(models, key=lambda m: m["size_bytes"])["ref"] if models else None


def build_prompt(task: str, answers: list[str]) -> str:
    blocks = "\n\n".join(
        f"### Réponse {i + 1}\n{a.strip() or '(aucune réponse)'}" for i, a in enumerate(answers)
    )
    keys = ", ".join(f'"{i + 1}": note' for i in range(len(answers)))
    return PROMPT.format(task=task, answers=blocks, keys=keys)


def judge_order(fight_id: str, slots: list[str]) -> list[str]:
    order = list(slots)
    random.Random(f"juge:{fight_id}").shuffle(order)
    return order


def parse_scores(raw: str, n: int) -> tuple[list[float], str]:
    data = json.loads(raw[raw.find("{") : raw.rfind("}") + 1])
    scores_in = data.get("scores") or {}
    scores = []
    for i in range(n):
        v = scores_in.get(str(i + 1), scores_in.get(i + 1))
        if v is None:
            raise ValueError(f"note manquante pour la réponse {i + 1}")
        scores.append(max(0.0, min(10.0, float(v))))
    return scores, str(data.get("raison") or "").strip()


_REF = re.compile(r"\b([Rr]éponses?)\s+(\d)((?:\s*(?:,|et|&)\s*\d)*)")


def name_answers(reason: str, order: list[str], names: dict[str, str]) -> str:
    """« les réponses 2 et 3 » (numéros du juge) → « les réponses de qwen3.5:4b et mistral »."""

    def one(d: str) -> str:
        i = int(d) - 1
        return names.get(order[i], d) if 0 <= i < len(order) else d

    def sub(m: re.Match) -> str:
        refs = re.sub(r"\d", lambda x: one(x.group()), m.group(2) + (m.group(3) or ""))
        return f"{m.group(1)} de {refs}"

    return _REF.sub(sub, reason)


def decide(scores_by_slot: dict[str, float]) -> tuple[str, str | None]:
    best = max(scores_by_slot.values())
    top = [s for s, v in scores_by_slot.items() if v == best]
    if best <= BAD_THRESHOLD:
        return "tous_mauvais", None
    if len(top) > 1:
        return "egalite", None
    return "gagnant", top[0]


async def judge_fight(registry: Registry, fight: dict, judge_ref: str | None = None) -> dict:
    """→ {judge, outcome, winner_slot, scores{slot: note}, reason, conflict}."""
    judge_ref = judge_ref or await pick_judge(registry)
    if not judge_ref:
        raise LookupError("aucun modèle disponible pour juger")
    done = [e for e in fight["entries"] if e["status"] == "termine"]
    if len(done) < 2:
        raise ValueError("il faut au moins 2 réponses terminées")
    order = judge_order(fight["id"], [e["slot"] for e in done])
    by_slot = {e["slot"]: e for e in done}
    prompt = build_prompt(fight["prompt"], [by_slot[s]["text"] or "" for s in order])
    conn, model = registry.resolve(judge_ref)
    opts = GenOptions(
        **{**JUDGE_OPTS.__dict__, "keep_alive": "1m" if conn.kind == "ollama" else None}
    )
    text = ""
    async for item in conn.stream(model, prompt, opts):
        if isinstance(item, Done):
            text = item.text
    scores, reason = parse_scores(text, len(order))
    names = {e["slot"]: e["model"].split("/", 1)[-1] for e in done}
    reason = name_answers(reason, order, names)
    scores_by_slot = dict(zip(order, scores, strict=True))
    outcome, winner = decide(scores_by_slot)
    return {
        "judge": judge_ref,
        "outcome": outcome,
        "winner_slot": winner,
        "scores": scores_by_slot,
        "reason": reason,
        "conflict": judge_ref in {e["model"] for e in done},
    }

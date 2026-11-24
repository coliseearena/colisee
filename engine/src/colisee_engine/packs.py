"""Packs d'épreuves : fichiers YAML (dossier `packs/` du dépôt, `COLISEE_PACKS_DIR`, et
`~/.local/share/colisee/packs` pour les tiens). Voir packs/README.md pour le format."""

from __future__ import annotations

import os
from pathlib import Path

import yaml

from colisee_engine.elo import CATEGORIES
from colisee_engine.graders import GRADERS
from colisee_engine.hardware import data_dir
from colisee_engine.i18n import CATEGORY_ALIASES, T

# Clés anglaises (format documenté) → clés internes historiques (françaises, toujours acceptées).
PACK_KEYS = {"title": "titre", "category": "categorie", "system": "systeme", "tasks": "epreuves"}
TASK_KEYS = {"grader": "juge", "system": "systeme"}
GRADER_KEYS = {"criteria": "criteres", "expected": "attendu"}
CRITERION_KEYS = {
    "contains": "contient", "not_contains": "absent", "max_words": "mots_max",
    "min_words": "mots_min", "language": "langue",
}  # fmt: skip


def _rename(d: dict, keys: dict) -> dict:
    return {keys.get(k, k): v for k, v in d.items()}


def normalize(pack: dict) -> dict:
    """Accepte le format anglais (title, tasks, grader, criteria…) et le format français."""
    if not isinstance(pack, dict):
        return pack
    p = _rename(pack, PACK_KEYS)
    if isinstance(p.get("categorie"), str):
        p["categorie"] = CATEGORY_ALIASES.get(p["categorie"], p["categorie"])
    tasks = []
    for e in p.get("epreuves") or []:
        if not isinstance(e, dict):
            tasks.append(e)
            continue
        e = _rename(e, TASK_KEYS)
        if isinstance(e.get("juge"), dict):
            j = _rename(e["juge"], GRADER_KEYS)
            if j.get("type") == "criteria":
                j["type"] = "criteres"
            if isinstance(j.get("criteres"), list):
                j["criteres"] = [
                    _rename(c, CRITERION_KEYS) if isinstance(c, dict) else c for c in j["criteres"]
                ]
            e["juge"] = j
        tasks.append(e)
    if "epreuves" in p:
        p["epreuves"] = tasks
    return p


REPO_PACKS = Path(__file__).resolve().parents[3] / "packs"


def pack_dirs() -> list[Path]:
    dirs = [Path(p) for p in os.environ.get("COLISEE_PACKS_DIR", "").split(os.pathsep) if p]
    return [*dirs, REPO_PACKS, data_dir() / "packs"]


class PackError(ValueError):
    pass


def validate(pack: dict, source: str = "?") -> dict:
    pack = normalize(pack)

    def need(cond: bool, msg: str) -> None:
        if not cond:
            raise PackError(f"{source} : {msg}")

    need(
        isinstance(pack, dict),
        T("the file must describe a YAML object", "le fichier doit décrire un objet YAML"),
    )
    need(
        isinstance(pack.get("pack"), str) and pack["pack"].strip(),
        T("`pack` field (identifier) required", "champ `pack` (identifiant) requis"),
    )
    pack.setdefault("titre", pack["pack"])
    pack.setdefault("lang", "en")
    pack.setdefault("categorie", "general")
    need(
        pack["categorie"] in CATEGORIES,
        T(f"unknown category: {pack['categorie']}", f"catégorie inconnue : {pack['categorie']}"),
    )
    eps = pack.get("epreuves")
    need(
        isinstance(eps, list) and eps,
        T("non-empty `tasks` list required", "liste `epreuves` non vide requise"),
    )
    seen = set()
    for i, e in enumerate(eps):
        where = T(f"task {i + 1}", f"épreuve {i + 1}")
        need(isinstance(e, dict), T(f"{where}: object expected", f"{where} : objet attendu"))
        e.setdefault("id", f"e{i + 1}")
        need(
            e["id"] not in seen,
            T(f"{where}: duplicate id ({e['id']})", f"{where} : id en double ({e['id']})"),
        )
        seen.add(e["id"])
        need(
            isinstance(e.get("prompt"), str) and e["prompt"].strip(),
            T(f"{where}: `prompt` required", f"{where} : `prompt` requis"),
        )
        j = e.get("juge")
        if j is None:
            continue  # pas de juge : rapidité et vote seulement
        need(
            isinstance(j, dict) and j.get("type") in GRADERS,
            T(
                f"{where}: grader.type among tests, json, criteria",
                f"{where} : juge.type parmi {', '.join(GRADERS)}",
            ),
        )
        if j["type"] == "tests":
            need(bool(j.get("tests")), T(f"{where}: `tests` required", f"{where} : `tests` requis"))
        if j["type"] == "json":
            need(
                bool(j.get("schema") or j.get("attendu")),
                T(
                    f"{where}: `schema` or `expected` required",
                    f"{where} : `schema` ou `attendu` requis",
                ),
            )
        if j["type"] == "criteres":
            need(
                isinstance(j.get("criteres"), list) and j["criteres"],
                T(f"{where}: `criteria` list required", f"{where} : liste `criteres` requise"),
            )
    return pack


def load_file(path: Path) -> dict:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        raise PackError(
            T(f"{path.name}: invalid YAML ({e})", f"{path.name} : YAML invalide ({e})")
        ) from None
    pack = validate(data, path.name)
    pack["_fichier"] = str(path)
    return pack


def load_all() -> tuple[dict[str, dict], list[str]]:
    """→ ({id: pack}, erreurs). Le premier dossier qui définit un id gagne."""
    packs, errors = {}, []
    for d in pack_dirs():
        if not d.is_dir():
            continue
        for f in sorted(d.glob("*.yaml")) + sorted(d.glob("*.yml")):
            try:
                p = load_file(f)
            except PackError as e:
                errors.append(str(e))
                continue
            packs.setdefault(p["pack"], p)
    return packs, errors


def summary(p: dict) -> dict:
    return {
        "id": p["pack"],
        "titre": p["titre"],
        "description": p.get("description", ""),
        "categorie": p["categorie"],
        "lang": p.get("lang", "en"),
        "epreuves": len(p["epreuves"]),
        "juges": sorted(
            {
                {"criteres": "criteria"}.get(t, t)
                for t in ((e.get("juge") or {}).get("type", "none") for e in p["epreuves"])
            }
        ),
    }

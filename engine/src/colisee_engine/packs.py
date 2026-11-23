"""Packs d'épreuves : fichiers YAML (dossier `packs/` du dépôt, `COLISEE_PACKS_DIR`, et
`~/.local/share/colisee/packs` pour les tiens). Voir packs/README.md pour le format."""

from __future__ import annotations

import os
from pathlib import Path

import yaml

from colisee_engine.elo import CATEGORIES
from colisee_engine.graders import GRADERS
from colisee_engine.hardware import data_dir

REPO_PACKS = Path(__file__).resolve().parents[3] / "packs"


def pack_dirs() -> list[Path]:
    dirs = [Path(p) for p in os.environ.get("COLISEE_PACKS_DIR", "").split(os.pathsep) if p]
    return [*dirs, REPO_PACKS, data_dir() / "packs"]


class PackError(ValueError):
    pass


def validate(pack: dict, source: str = "?") -> dict:
    def need(cond: bool, msg: str) -> None:
        if not cond:
            raise PackError(f"{source} : {msg}")

    need(isinstance(pack, dict), "le fichier doit décrire un objet YAML")
    need(
        isinstance(pack.get("pack"), str) and pack["pack"].strip(),
        "champ `pack` (identifiant) requis",
    )
    pack.setdefault("titre", pack["pack"])
    pack.setdefault("categorie", "general")
    need(pack["categorie"] in CATEGORIES, f"catégorie inconnue : {pack['categorie']}")
    eps = pack.get("epreuves")
    need(isinstance(eps, list) and eps, "liste `epreuves` non vide requise")
    seen = set()
    for i, e in enumerate(eps):
        where = f"épreuve {i + 1}"
        need(isinstance(e, dict), f"{where} : objet attendu")
        e.setdefault("id", f"e{i + 1}")
        need(e["id"] not in seen, f"{where} : id en double ({e['id']})")
        seen.add(e["id"])
        need(isinstance(e.get("prompt"), str) and e["prompt"].strip(), f"{where} : `prompt` requis")
        j = e.get("juge")
        if j is None:
            continue  # pas de juge : rapidité et vote seulement
        need(
            isinstance(j, dict) and j.get("type") in GRADERS,
            f"{where} : juge.type parmi {', '.join(GRADERS)}",
        )
        if j["type"] == "tests":
            need(bool(j.get("tests")), f"{where} : `tests` requis")
        if j["type"] == "json":
            need(
                bool(j.get("schema") or j.get("attendu")), f"{where} : `schema` ou `attendu` requis"
            )
        if j["type"] == "criteres":
            need(
                isinstance(j.get("criteres"), list) and j["criteres"],
                f"{where} : liste `criteres` requise",
            )
    return pack


def load_file(path: Path) -> dict:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        raise PackError(f"{path.name} : YAML invalide ({e})") from None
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
        "epreuves": len(p["epreuves"]),
        "juges": sorted({(e.get("juge") or {}).get("type", "aucun") for e in p["epreuves"]}),
    }

"""Mode démo : une base jetable remplie de vrais combats enregistrés sur Samson (Ryzen 7 6800H,
32 Go, sans GPU dédié). On peut tout rejouer, voter, voir le conseil, sans aucun moteur installé.

`colisee demo-export id… > demo.json` produit le fichier à partir de combats réels.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from colisee_engine.db import DB

DEMO_FILE = Path(__file__).with_name("demo_data.json")
TABLES = {"fights": "id", "entries": "fight_id", "pack_runs": "id", "machines": "id"}


def export_demo(db: DB, fight_ids: list[str], pack_run_ids: list[str] = ()) -> dict:
    def one(table: str, key: str):
        return dict(db._x(f"SELECT * FROM {table} WHERE {TABLES[table]}=?", (key,)).fetchone())

    ids = set(fight_ids)
    for rid in pack_run_ids:
        ids |= {f["id"] for f in db.pack_run_fights(rid)}
    rows = {t: [] for t in TABLES}
    for fid in sorted(ids):
        f = dict(db._x("SELECT * FROM fights WHERE id=?", (fid,)).fetchone())
        rows["fights"].append(f)
        rows["entries"] += [
            dict(r) for r in db._x("SELECT * FROM entries WHERE fight_id=?", (fid,))
        ]
    rows["pack_runs"] = [
        dict(db._x("SELECT * FROM pack_runs WHERE id=?", (r,)).fetchone()) for r in pack_run_ids
    ]
    mids = {f["machine_id"] for f in rows["fights"] if f["machine_id"]}
    rows["machines"] = [
        dict(db._x("SELECT * FROM machines WHERE id=?", (m,)).fetchone()) for m in mids
    ]
    return {"format": "colisee-demo/1", **rows}


def seed(db: DB, data: dict) -> None:
    for table in ("machines", "pack_runs", "fights", "entries"):
        for row in data.get(table, []):
            cols = ", ".join(row)
            marks = ",".join("?" * len(row))
            db._x(f"INSERT OR IGNORE INTO {table}({cols}) VALUES ({marks})", tuple(row.values()))


def demo_db() -> DB:
    """Base temporaire, recréée à chaque démarrage (les votes de démo ne durent pas)."""
    path = Path(tempfile.mkdtemp(prefix="colisee-demo-")) / "demo.db"
    db = DB(path)
    seed(db, json.loads(DEMO_FILE.read_text(encoding="utf-8")))
    return db

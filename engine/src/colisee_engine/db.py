"""Stockage SQLite des combats, de leurs participants et des profils machine."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS machines (
    id TEXT PRIMARY KEY,
    profile TEXT NOT NULL,
    first_seen REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS fights (
    id TEXT PRIMARY KEY,
    prompt TEXT NOT NULL,
    system TEXT,
    options TEXT NOT NULL,
    mode_requested TEXT NOT NULL,
    mode TEXT,
    mode_reason TEXT,
    status TEXT NOT NULL,
    error TEXT,
    machine_id TEXT REFERENCES machines(id),
    created_at REAL NOT NULL,
    started_at REAL,
    finished_at REAL
);
CREATE TABLE IF NOT EXISTS entries (
    fight_id TEXT NOT NULL REFERENCES fights(id) ON DELETE CASCADE,
    slot TEXT NOT NULL,
    model TEXT NOT NULL,
    status TEXT NOT NULL,
    text TEXT,
    reasoning TEXT,
    text_hash TEXT,
    metrics TEXT,
    hardware TEXT,
    timeline TEXT,
    error TEXT,
    started_at REAL,
    finished_at REAL,
    PRIMARY KEY (fight_id, slot)
);
CREATE INDEX IF NOT EXISTS fights_created ON fights(created_at DESC);
CREATE TABLE IF NOT EXISTS votes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fight_id TEXT NOT NULL UNIQUE REFERENCES fights(id) ON DELETE CASCADE,
    outcome TEXT NOT NULL,
    winner_slot TEXT,
    category TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS verdicts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fight_id TEXT NOT NULL UNIQUE REFERENCES fights(id) ON DELETE CASCADE,
    status TEXT NOT NULL,
    judge TEXT,
    outcome TEXT,
    winner_slot TEXT,
    scores TEXT,
    reason TEXT,
    conflict INTEGER NOT NULL DEFAULT 0,
    error TEXT,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS pack_runs (
    id TEXT PRIMARY KEY,
    pack TEXT NOT NULL,
    titre TEXT NOT NULL,
    models TEXT NOT NULL,
    created_at REAL NOT NULL
);
"""

# (table, colonne, définition) ajoutées aux bases créées par une version précédente.
MIGRATIONS = [
    ("fights", "category", "TEXT NOT NULL DEFAULT 'general'"),
    ("fights", "pack_run_id", "TEXT"),
    ("fights", "epreuve", "TEXT"),
    ("fights", "juge", "TEXT"),
    ("entries", "score", "REAL"),
    ("entries", "score_detail", "TEXT"),
    ("verdicts", "points", "TEXT"),
]

JSON_COLS = {
    "options", "metrics", "hardware", "timeline", "profile", "scores", "juge", "score_detail",
    "models", "points",
}  # fmt: skip

# Statuts d'un combat : en_attente → en_cours → termine | annule | erreur | interrompu
# Statuts d'un participant : en_attente → en_cours → termine | annule | erreur
FINAL = {"termine", "annule", "erreur", "interrompu"}


def _row(r: sqlite3.Row | None) -> dict | None:
    if r is None:
        return None
    d = dict(r)
    for k in JSON_COLS & d.keys():
        if d[k] is not None:
            d[k] = json.loads(d[k])
    return d


class DB:
    def __init__(self, path: Path | str) -> None:
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._c = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self._c.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock:
            self._c.execute("PRAGMA journal_mode=WAL")
            self._c.execute("PRAGMA foreign_keys=ON")
            self._c.executescript(SCHEMA)
            for table, col, ddl in MIGRATIONS:
                cols = {r[1] for r in self._c.execute(f"PRAGMA table_info({table})")}
                if col not in cols:
                    self._c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")

    def _x(self, sql: str, args: tuple = ()) -> sqlite3.Cursor:
        with self._lock:
            return self._c.execute(sql, args)

    def close(self) -> None:
        self._c.close()

    # --- machines
    def upsert_machine(self, profile: dict) -> str:
        self._x(
            "INSERT INTO machines(id, profile, first_seen) VALUES (?,?,?) "
            "ON CONFLICT(id) DO UPDATE SET profile=excluded.profile",
            (profile["id"], json.dumps(profile, ensure_ascii=False), time.time()),
        )
        return profile["id"]

    def get_machine(self, mid: str) -> dict | None:
        return _row(self._x("SELECT * FROM machines WHERE id=?", (mid,)).fetchone())

    # --- combats
    def create_fight(
        self,
        prompt: str,
        system: str | None,
        options: dict,
        models: list[str],
        mode: str,
        category: str = "general",
        pack_run_id: str | None = None,
        epreuve: str | None = None,
        juge: dict | None = None,
    ) -> str:
        fid = uuid.uuid4().hex[:12]
        now = time.time()
        with self._lock:
            self._c.execute("BEGIN")
            self._c.execute(
                "INSERT INTO fights(id, prompt, system, options, mode_requested, status,"
                " created_at, category, pack_run_id, epreuve, juge)"
                " VALUES (?,?,?,?,?, 'en_attente', ?,?,?,?,?)",
                (
                    fid,
                    prompt,
                    system,
                    json.dumps(options),
                    mode,
                    now,
                    category,
                    pack_run_id,
                    epreuve,
                    json.dumps(juge, ensure_ascii=False) if juge else None,
                ),  # fmt: skip
            )
            for i, m in enumerate(models):
                self._c.execute(
                    "INSERT INTO entries(fight_id, slot, model, status)"
                    " VALUES (?,?,?, 'en_attente')",
                    (fid, "ABCDEF"[i], m),
                )
            self._c.execute("COMMIT")
        return fid

    def update_fight(self, fid: str, **cols) -> None:
        sets = ", ".join(f"{k}=?" for k in cols)
        self._x(f"UPDATE fights SET {sets} WHERE id=?", (*cols.values(), fid))

    def update_entry(self, fid: str, slot: str, **cols) -> None:
        vals = [json.dumps(v, ensure_ascii=False) if k in JSON_COLS else v for k, v in cols.items()]
        sets = ", ".join(f"{k}=?" for k in cols)
        self._x(f"UPDATE entries SET {sets} WHERE fight_id=? AND slot=?", (*vals, fid, slot))

    def get_fight(self, fid: str, timeline: bool = False) -> dict | None:
        f = _row(self._x("SELECT * FROM fights WHERE id=?", (fid,)).fetchone())
        if f is None:
            return None
        cols = "*" if timeline else "fight_id, slot, model, status, text, reasoning, text_hash,"
        cols += (
            ""
            if timeline
            else " metrics, hardware, error, started_at, finished_at, score, score_detail"
        )
        f["entries"] = [
            _row(r)
            for r in self._x(
                f"SELECT {cols} FROM entries WHERE fight_id=? ORDER BY slot", (fid,)
            ).fetchall()
        ]
        return f

    def list_fights(self, limit: int = 20) -> list[dict]:
        rows = self._x(
            "SELECT f.id, f.prompt, f.status, f.mode, f.created_at, f.category, "
            "(SELECT outcome FROM votes v WHERE v.fight_id=f.id) AS vote, "
            "group_concat(e.model, ' · ') AS models FROM fights f "
            "JOIN entries e ON e.fight_id=f.id GROUP BY f.id ORDER BY f.created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]

    # --- votes
    def set_vote(self, fid: str, outcome: str, winner_slot: str | None, category: str) -> None:
        """Un vote par combat : revoter remplace le précédent."""
        self._x(
            "INSERT INTO votes(fight_id, outcome, winner_slot, category, created_at)"
            " VALUES (?,?,?,?,?) ON CONFLICT(fight_id) DO UPDATE SET outcome=excluded.outcome,"
            " winner_slot=excluded.winner_slot, category=excluded.category",
            (fid, outcome, winner_slot, category, time.time()),
        )
        self.update_fight(fid, category=category)

    def delete_vote(self, fid: str) -> bool:
        return self._x("DELETE FROM votes WHERE fight_id=?", (fid,)).rowcount > 0

    def get_vote(self, fid: str) -> dict | None:
        return _row(self._x("SELECT * FROM votes WHERE fight_id=?", (fid,)).fetchone())

    # --- verdicts du juge
    def set_verdict(self, fid: str, status: str, **cols) -> None:
        cols = {k: (json.dumps(v) if k in ("scores", "points") else v) for k, v in cols.items()}
        if "conflict" in cols:
            cols["conflict"] = int(bool(cols["conflict"]))
        names = ["fight_id", "status", "created_at", *cols]
        vals = [fid, status, time.time(), *cols.values()]
        updates = ", ".join(f"{k}=excluded.{k}" for k in names[1:])
        self._x(
            f"INSERT INTO verdicts({', '.join(names)}) VALUES ({','.join('?' * len(names))})"
            f" ON CONFLICT(fight_id) DO UPDATE SET {updates}",
            tuple(vals),
        )

    def get_verdict(self, fid: str) -> dict | None:
        v = _row(self._x("SELECT * FROM verdicts WHERE fight_id=?", (fid,)).fetchone())
        if v:
            v["conflict"] = bool(v["conflict"])
        return v

    def speed_stats(self) -> dict[str, dict]:
        """Par modèle : débit moyen (tok/s) et arrivée moyenne (s, chargement exclu).

        Les combats en parallèle sont exclus : les modèles s'y partagent la machine, leur débit
        n'est pas le leur (ils comptent quand même dans le classement, à armes égales).
        """
        acc: dict[str, list[tuple[float, float]]] = {}
        for r in self._x(
            "SELECT e.model, e.metrics FROM entries e JOIN fights f ON f.id=e.fight_id"
            " WHERE e.status='termine' AND COALESCE(f.mode, '') != 'parallele'"
        ).fetchall():
            m = json.loads(r["metrics"] or "{}")
            if m.get("tok_s") is not None:
                acc.setdefault(r["model"], []).append((m["tok_s"], m.get("gen_s") or 0.0))
        return {
            model: {
                "tok_s_avg": round(sum(t for t, _ in v) / len(v), 1),
                "arrival_avg": round(sum(g for _, g in v) / len(v), 2),
                "runs": len(v),
            }
            for model, v in acc.items()
        }

    def votes(self, source: str = "votes") -> list[dict]:
        """Votes (ou choix de Colisée) chronologiques, avec les modèles terminés de chaque combat.

        Les votes « delegue » (laisser Colisée choisir) ne comptent pas dans le classement perso.
        """
        if source == "auto":
            sql = (
                "SELECT v.id, v.fight_id, v.outcome, v.winner_slot, f.category, v.created_at,"
                " f.prompt FROM verdicts v JOIN fights f ON f.id=v.fight_id"
                " WHERE v.status='termine' ORDER BY f.created_at, v.id"
            )
        else:
            sql = (
                "SELECT v.*, f.prompt FROM votes v JOIN fights f ON f.id=v.fight_id"
                " WHERE v.outcome != 'delegue' ORDER BY v.created_at, v.id"
            )
        out = []
        for v in self._x(sql).fetchall():
            v = dict(v)
            entries = self._x(
                "SELECT slot, model FROM entries WHERE fight_id=? AND status='termine'"
                " ORDER BY slot",
                (v["fight_id"],),
            ).fetchall()
            by_slot = {e["slot"]: e["model"] for e in entries}
            v["models"] = list(by_slot.values())
            v["winner"] = by_slot.get(v["winner_slot"]) if v["winner_slot"] else None
            if len(v["models"]) >= 2:
                out.append(v)
        return out

    # --- séries de packs
    def create_pack_run(self, pack: str, titre: str, models: list[str]) -> str:
        rid = uuid.uuid4().hex[:12]
        self._x(
            "INSERT INTO pack_runs(id, pack, titre, models, created_at) VALUES (?,?,?,?,?)",
            (rid, pack, titre, json.dumps(models), time.time()),
        )
        return rid

    def get_pack_run(self, rid: str) -> dict | None:
        return _row(self._x("SELECT * FROM pack_runs WHERE id=?", (rid,)).fetchone())

    def list_pack_runs(self, limit: int = 20) -> list[dict]:
        rows = self._x(
            "SELECT * FROM pack_runs ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
        return [_row(r) for r in rows]

    def pack_run_fights(self, rid: str) -> list[dict]:
        ids = self._x(
            "SELECT id FROM fights WHERE pack_run_id=? ORDER BY created_at", (rid,)
        ).fetchall()
        return [self.get_fight(r["id"]) for r in ids]

    def fights_with_status(self, *statuses: str) -> list[str]:
        q = ",".join("?" * len(statuses))
        rows = self._x(
            f"SELECT id FROM fights WHERE status IN ({q}) ORDER BY created_at", statuses
        ).fetchall()
        return [r["id"] for r in rows]

    def mark_interrupted(self) -> list[str]:
        """Au démarrage : ce qui tournait quand le processus s'est arrêté devient « interrompu »."""
        ids = self.fights_with_status("en_cours")
        for fid in ids:
            self.update_fight(fid, status="interrompu")
            self._x(
                "UPDATE entries SET status='en_attente' WHERE fight_id=? AND status='en_cours'",
                (fid,),
            )
        return ids

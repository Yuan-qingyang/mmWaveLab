"""Explicit, local-only experiment snapshots. No plugin code or input paths."""
from contextlib import closing
from datetime import datetime
import json
from pathlib import Path
import sqlite3
from . import __version__


class Archive:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.open()) as db:
            db.execute(
                """CREATE TABLE IF NOT EXISTS experiments (
                id INTEGER PRIMARY KEY, name TEXT, created TEXT, version TEXT,
                settings TEXT, preview BLOB, results BLOB)"""
            )

    def open(self):
        return sqlite3.connect(self.path, timeout=1)

    def save(self, name, cfg, workflow, preview, results):
        if not name.strip():
            raise ValueError("请输入实验名")
        state = json.dumps(dict(config=cfg, state=workflow), ensure_ascii=False, allow_nan=False)
        with closing(self.open()) as db, db:
            cur = db.execute(
                "INSERT INTO experiments VALUES(NULL,?,?,?,?,?,?)",
                (
                    name.strip(),
                    datetime.now().astimezone().isoformat(timespec="seconds"),
                    __version__,
                    state,
                    preview,
                    results,
                ),
            )
            return cur.lastrowid

    def entries(self):
        with closing(self.open()) as db:
            return db.execute(
                "SELECT id,name,created,version FROM experiments ORDER BY id DESC"
            ).fetchall()

    def read(self, key):
        with closing(self.open()) as db:
            row = db.execute(
                "SELECT settings,preview,results FROM experiments WHERE id=?", (key,)
            ).fetchone()
        if not row:
            raise ValueError("实验已不存在")
        return json.loads(row[0]), row[1], row[2]

    def delete(self, key):
        with closing(self.open()) as db, db:
            db.execute("DELETE FROM experiments WHERE id=?", (key,))

"""Собственная база Anshlif: SQLite (один файл anshlif.db в папке данных).

Таблицы:
  docs(coll, id, data, updated) — документы интерфейса: образцы (samples), эталоны-метки (refs) и т. д.;
  library(key, data, user_modified, updated) — библиотека минералов (засевается из library.py);
  meta(key, value) — версия схемы и библиотеки.
Режим WAL: запись не блокирует чтение; ежедневная резервная копия (хранится 14 последних).
"""
from __future__ import annotations

import datetime
import json
import sqlite3
import threading
import time
from pathlib import Path

from . import library

SCHEMA = """
CREATE TABLE IF NOT EXISTS docs (coll TEXT NOT NULL, id TEXT NOT NULL, data TEXT NOT NULL, updated REAL NOT NULL, PRIMARY KEY (coll, id));
CREATE TABLE IF NOT EXISTS library (key TEXT PRIMARY KEY, data TEXT NOT NULL, user_modified INTEGER NOT NULL DEFAULT 0, updated REAL NOT NULL);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
"""


class Store:
    def __init__(self, path: Path, backups: Path | None = None, keep: int = 14):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.con = self._open()
        self.backup_dir = backups
        self.keep = keep
        self.seed_library()
        if backups:
            try:
                self.daily_backup()
            except Exception:
                pass

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(str(self.path), check_same_thread=False, timeout=30)
        try:
            con.execute("PRAGMA journal_mode=WAL")
            con.execute("PRAGMA synchronous=NORMAL")
            con.executescript(SCHEMA)
            ok = con.execute("PRAGMA quick_check").fetchone()[0]
            if ok != "ok":
                raise sqlite3.DatabaseError(ok)
            return con
        except Exception:
            con.close()  # Windows не даёт переместить открытый файл
            raise

    def _open(self) -> sqlite3.Connection:
        try:
            return self._connect()
        except sqlite3.DatabaseError:
            # повреждённый файл: откладываем в сторону (с журналами WAL) и начинаем с последней резервной копии
            stamp = f"{datetime.datetime.now():%Y%m%d-%H%M%S}"
            for suf in ("", "-wal", "-shm"):
                src = Path(str(self.path) + suf)
                if src.exists():
                    dst = self.path.with_name(f"{self.path.stem}.broken-{stamp}{self.path.suffix}{suf}")
                    try:
                        src.replace(dst)
                    except OSError:
                        try:
                            src.unlink()
                        except OSError:
                            pass
            bk = sorted((self.path.parent / "backups").glob("anshlif-*.db"))
            if bk:
                import shutil
                shutil.copyfile(bk[-1], self.path)
            return self._connect()

    # ---- документы -------------------------------------------------------------
    def list(self, coll: str) -> list[dict]:
        with self.lock:
            rows = self.con.execute("SELECT id, data FROM docs WHERE coll=? ORDER BY id", (coll,)).fetchall()
        return [{"id": i, "data": json.loads(d)} for i, d in rows]

    def get(self, coll: str, id_: str):
        with self.lock:
            r = self.con.execute("SELECT data FROM docs WHERE coll=? AND id=?", (coll, id_)).fetchone()
        return json.loads(r[0]) if r else None

    def put(self, coll: str, id_: str, data) -> None:
        txt = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
        json.loads(txt)  # проверка
        with self.lock, self.con:
            self.con.execute("INSERT INTO docs(coll,id,data,updated) VALUES(?,?,?,?) ON CONFLICT(coll,id) DO UPDATE SET data=excluded.data, updated=excluded.updated",
                             (coll, id_, txt, time.time()))

    def delete(self, coll: str, id_: str) -> None:
        with self.lock, self.con:
            self.con.execute("DELETE FROM docs WHERE coll=? AND id=?", (coll, id_))

    def counts(self) -> dict:
        with self.lock:
            return {c: n for c, n in self.con.execute("SELECT coll, COUNT(*) FROM docs GROUP BY coll")}

    # ---- библиотека минералов -----------------------------------------------------
    def seed_library(self) -> None:
        with self.lock, self.con:
            cur = self.con.execute("SELECT value FROM meta WHERE key='library_version'").fetchone()
            ver = int(cur[0]) if cur else 0
            now = time.time()
            for k, m in library.defaults().items():
                row = self.con.execute("SELECT user_modified FROM library WHERE key=?", (k,)).fetchone()
                if row is None or (ver < library.LIBRARY_VERSION and not row[0]):
                    self.con.execute("INSERT OR REPLACE INTO library(key,data,user_modified,updated) VALUES(?,?,0,?)",
                                     (k, json.dumps(m, ensure_ascii=False), now))
            self.con.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('library_version',?)", (str(library.LIBRARY_VERSION),))

    def library(self) -> dict:
        with self.lock:
            rows = self.con.execute("SELECT key, data, user_modified FROM library").fetchall()
        order = [m["k"] for m in library.MINERALS]
        out = []
        for k, d, um in rows:
            m = json.loads(d)
            m["user_modified"] = bool(um)
            if um:  # исходные значения из поставки — чтобы пользователь видел, что именно изменил
                d0 = next((x for x in library.MINERALS if x["k"] == k), None)
                if d0:
                    m["default"] = {f: d0.get(f) for f in library.EDITABLE if f not in ("look", "tell")}
            out.append(m)
        out.sort(key=lambda m: order.index(m["k"]) if m["k"] in order else 999)
        return {"version": library.LIBRARY_VERSION, "minerals": out, "deposits": library.DEPOSITS, "editable": list(library.EDITABLE)}

    def update_mineral(self, key: str, changes: dict) -> dict:
        with self.lock, self.con:
            row = self.con.execute("SELECT data FROM library WHERE key=?", (key,)).fetchone()
            if not row:
                raise KeyError(key)
            m = json.loads(row[0])
            for f in library.EDITABLE:
                if f in changes:
                    v = changes[f]
                    if f in ("look", "tell"):
                        m[f] = str(v)[:600]
                    else:
                        v = float(v)
                        if not (0 < v < 100) and f not in ("an",):
                            raise ValueError(f"{f}: недопустимое значение {v}")
                        m[f] = v
            self.con.execute("UPDATE library SET data=?, user_modified=1, updated=? WHERE key=?", (json.dumps(m, ensure_ascii=False), time.time(), key))
            return m

    def reset_library(self) -> None:
        with self.lock, self.con:
            self.con.execute("DELETE FROM library")
            self.con.execute("DELETE FROM meta WHERE key='library_version'")
        self.seed_library()

    # ---- резервные копии ------------------------------------------------------------
    def daily_backup(self) -> Path | None:
        d = Path(self.backup_dir)
        d.mkdir(parents=True, exist_ok=True)
        dst = d / f"anshlif-{datetime.date.today():%Y-%m-%d}.db"
        if dst.exists():
            return None
        with self.lock:
            b = sqlite3.connect(str(dst))
            self.con.backup(b)
            b.close()
        olds = sorted(d.glob("anshlif-*.db"))
        for p in olds[:-self.keep]:
            try:
                p.unlink()
            except OSError:
                pass
        return dst

    def close(self):
        with self.lock:
            self.con.close()

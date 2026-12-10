"""SQLiteStore: local default. One short-lived connection per call or transaction (thread-safe)."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from .base import COLUMNS, JSON_COLS, Ops, Store, Txn, key_values, pk_fields
from .growth_schema import TYPES_G
from .supply_schema import TYPES_S

_TYPES = {
    "sales_inr": "INTEGER", "qty_ordered": "INTEGER", "qty_dispatched": "INTEGER", "qty_received": "INTEGER",
    "credit_days": "INTEGER", "moq_units": "INTEGER", "undone": "INTEGER", "calls": "INTEGER",
    "margin_pct": "REAL", "promo_funding_pct": "REAL", "growth_pct": "REAL", "share_pct": "REAL",
    "market_share_pct": "REAL", "call_seconds": "REAL",
}  # fmt: skip
_TYPES.update(TYPES_G)
_TYPES.update(TYPES_S)


def _schema() -> str:
    out = []
    for t, cols in COLUMNS.items():
        pk = pk_fields(t)
        defs = []
        for c in cols:
            d = f"{c} {_TYPES.get(c, 'TEXT')}"
            if t == "events" and c == "id":
                d = "id INTEGER PRIMARY KEY AUTOINCREMENT"
            elif len(pk) == 1 and c == pk[0]:
                d += " PRIMARY KEY"
            elif t == "events" and c == "undone":
                d += " DEFAULT 0"
            defs.append(d)
        if len(pk) > 1:
            defs.append(f"PRIMARY KEY ({', '.join(pk)})")
        out.append(f"CREATE TABLE IF NOT EXISTS {t}({', '.join(defs)});")
    return "\n".join(out)


def _check(table: str, cols: list[str]) -> None:
    if table not in COLUMNS:
        raise KeyError(f"unknown table {table}")
    for c in cols:
        if c not in COLUMNS[table]:
            raise KeyError(f"unknown column {table}.{c}")


def _enc(table: str, row: dict) -> dict:
    js = JSON_COLS.get(table, set())
    out = {}
    for k, v in row.items():
        if k in js and v is not None and not isinstance(v, str):
            v = json.dumps(v, ensure_ascii=False)
        out[k] = v
    return out


def _dec(table: str, row: sqlite3.Row) -> dict:
    d = dict(row)
    for k in JSON_COLS.get(table, ()):
        v = d.get(k)
        if isinstance(v, str):
            try:
                d[k] = json.loads(v)
            except ValueError:
                d[k] = None
    return d


class _SqlOps(Ops):
    def __init__(self, conn: sqlite3.Connection):
        self.c = conn

    def get(self, table: str, key: Any) -> dict | None:
        flds = pk_fields(table)
        _check(table, flds)
        r = self.c.execute(f"SELECT * FROM {table} WHERE " + " AND ".join(f"{f}=?" for f in flds),  # noqa: S608
                           key_values(table, key)).fetchone()  # fmt: skip
        return _dec(table, r) if r else None

    def find(self, table, where=None, order_by=None, desc=False, limit=None) -> list[dict]:
        where = where or {}
        order = [order_by] if isinstance(order_by, str) else list(order_by or [])
        _check(table, list(where) + order)
        sql = f"SELECT * FROM {table}"  # noqa: S608
        args: list[Any] = []
        conds = []
        for k, v in where.items():
            if v is None:
                conds.append(f"{k} IS NULL")
            else:
                conds.append(f"{k}=?")
                args.append(v)
        if conds:
            sql += " WHERE " + " AND ".join(conds)
        d = " DESC" if desc else ""
        sql += " ORDER BY " + ", ".join([f"{o}{d}" for o in order] + [f"rowid{d}"])
        if limit:
            sql += f" LIMIT {int(limit)}"
        return [_dec(table, r) for r in self.c.execute(sql, args).fetchall()]

    def put(self, table: str, row: dict) -> None:
        row = _enc(table, {c: row.get(c) for c in COLUMNS[table] if c in row or c != "undone"})
        _check(table, list(row))
        cols = ", ".join(row)
        self.c.execute(f"INSERT OR REPLACE INTO {table} ({cols}) VALUES ({', '.join('?' for _ in row)})",  # noqa: S608
                       list(row.values()))  # fmt: skip

    def update(self, table: str, key: Any, fields: dict[str, Any]) -> None:
        fields = _enc(table, fields)
        flds = pk_fields(table)
        _check(table, list(fields) + flds)
        cur = self.c.execute(
            f"UPDATE {table} SET " + ", ".join(f"{k}=?" for k in fields)  # noqa: S608
            + " WHERE " + " AND ".join(f"{f}=?" for f in flds),
            [*fields.values(), *key_values(table, key)],
        )
        if cur.rowcount == 0:
            raise KeyError(f"{table} {key} not found")

    def delete(self, table: str, key: Any) -> None:
        flds = pk_fields(table)
        _check(table, flds)
        self.c.execute(f"DELETE FROM {table} WHERE " + " AND ".join(f"{f}=?" for f in flds),  # noqa: S608
                       key_values(table, key))  # fmt: skip


class _SqliteTxn(_SqlOps, Txn):
    pass


class SQLiteStore(_SqlOps, Store):
    def __init__(self, path_fn: Callable[[], Path]):
        self._path_fn = path_fn
        self._inited: set[Path] = set()

    @contextmanager
    def _conn(self, begin: bool = False) -> Iterator[sqlite3.Connection]:
        p = self._path_fn()
        p.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(p, timeout=15, isolation_level=None)
        conn.row_factory = sqlite3.Row
        try:
            if p not in self._inited:
                conn.execute("PRAGMA journal_mode=WAL")
                conn.executescript(_schema())
                self._inited.add(p)
            if begin:
                conn.execute("BEGIN IMMEDIATE")
            yield conn
            if begin:
                conn.execute("COMMIT")
        except BaseException:
            if begin and conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    # Store-level (autocommit) operations: one connection each.
    def get(self, table, key):
        with self._conn() as c:
            return _SqlOps(c).get(table, key)

    def find(self, table, where=None, order_by=None, desc=False, limit=None):
        with self._conn() as c:
            return _SqlOps(c).find(table, where, order_by, desc, limit)

    def put(self, table, row):
        with self._conn() as c:
            _SqlOps(c).put(table, row)

    def update(self, table, key, fields):
        with self._conn() as c:
            _SqlOps(c).update(table, key, fields)

    def delete(self, table, key):
        with self._conn() as c:
            _SqlOps(c).delete(table, key)

    def transaction(self, fn: Callable[[Txn], Any]) -> Any:
        with self._conn(begin=True) as c:
            return fn(_SqliteTxn(c))

    def insert_event(self, row: dict) -> int:
        row = _enc("events", {k: v for k, v in row.items() if k != "id"})
        row.setdefault("undone", 0)
        cols = ", ".join(row)
        with self._conn() as c:
            cur = c.execute(f"INSERT INTO events({cols}) VALUES ({', '.join('?' for _ in row)})", list(row.values()))  # noqa: S608
            return int(cur.lastrowid or 0)

    def bulk_put(self, table: str, rows: list[dict]) -> None:
        with self._conn(begin=True) as c:
            ops = _SqlOps(c)
            for r in rows:
                ops.put(table, r)

    def clear(self) -> None:
        from .base import RESET_TABLES

        with self._conn(begin=True) as c:
            for t in RESET_TABLES:
                c.execute(f"DELETE FROM {t}")  # noqa: S608
            c.execute("DELETE FROM sqlite_sequence")

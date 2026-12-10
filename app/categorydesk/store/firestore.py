"""FirestoreStore: collections mirror the SQLite tables (document id = primary key).

- Multi-write atomicity (reschedule_slot, approval apply, undo, usage, event ids) uses Firestore transactions.
- Only single-field equality filters go to the server and ordering is done here, so no composite indexes are needed.
- Event ids come from a counter document (meta/event_seq) bumped in the same transaction that writes the event.
- Cross-instance /ws/events: start_listeners() attaches on_snapshot listeners to `events` and `approvals`;
  every Cloud Run instance then re-publishes changes made by any instance to its own websocket clients.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Any

from .base import COLUMNS, JSON_COLS, RESET_TABLES, Ops, Store, Txn, doc_id, pk_fields, sort_key

META = "meta"
SEQ_DOC = "event_seq"


def _json_safe(v: Any) -> Any:
    return json.loads(json.dumps(v, ensure_ascii=False))


def _encode(table: str, row: dict) -> dict:
    js = JSON_COLS.get(table, set())
    out = {}
    for c in COLUMNS[table]:
        v = row.get(c)
        if c == "undone":
            v = int(v or 0)
        elif c in js and v is not None:
            v = json.loads(v) if isinstance(v, str) else _json_safe(v)
        out[c] = v
    out["_n"] = time.time_ns()  # insertion order, the tie-break SQLite gets from rowid
    return out


def _decode(d: dict) -> dict:
    return {k: v for k, v in d.items() if not k.startswith("_")}


class _FsOps(Ops):
    def __init__(self, client: Any, txn: Any = None):
        self.client = client
        self.txn = txn

    def _ref(self, table: str, key: Any):
        return self.client.collection(table).document(doc_id(table, key))

    def _pk(self, table: str, row: dict) -> dict:
        return {f: row[f] for f in pk_fields(table)}

    def get(self, table: str, key: Any) -> dict | None:
        ref = self._ref(table, key)
        snap = ref.get(transaction=self.txn) if self.txn else ref.get()
        return _decode(snap.to_dict()) if snap.exists else None

    def _stream(self, table: str, where: dict[str, Any]) -> list[dict]:
        from google.cloud.firestore_v1.base_query import FieldFilter

        q = self.client.collection(table)
        server = next(((k, v) for k, v in where.items() if v is not None), None)
        if server:
            q = q.where(filter=FieldFilter(server[0], "==", server[1]))
        docs = q.stream(transaction=self.txn) if self.txn else q.stream()
        rows = [d.to_dict() for d in docs]
        return [r for r in rows if all(r.get(k) == v for k, v in where.items())]

    def find(self, table, where=None, order_by=None, desc=False, limit=None) -> list[dict]:
        where = where or {}
        order = [order_by] if isinstance(order_by, str) else list(order_by or [])
        if not self.txn and not where and order == ["id"] and limit:
            # newest-N events: the server does it (single-field index, no composite index)
            q = self.client.collection(table).order_by("id", direction="DESCENDING" if desc else "ASCENDING").limit(limit)
            return [_decode(d.to_dict()) for d in q.stream()]
        rows = self._stream(table, where)
        rows.sort(key=lambda r: r.get("_n", 0), reverse=desc)  # insertion order is the final tie-break
        if order:
            rows.sort(key=lambda r: sort_key(r, order), reverse=desc)
        return [_decode(r) for r in (rows[:limit] if limit else rows)]

    def put(self, table: str, row: dict) -> None:
        ref, data = self._ref(table, self._pk(table, row)), _encode(table, row)
        self.txn.set(ref, data) if self.txn else ref.set(data)

    def update(self, table: str, key: Any, fields: dict[str, Any]) -> None:
        js = JSON_COLS.get(table, set())
        data = {k: (_json_safe(v) if k in js and v is not None else v) for k, v in fields.items()}
        if "undone" in data:
            data["undone"] = int(data["undone"] or 0)
        ref = self._ref(table, key)
        try:
            self.txn.update(ref, data) if self.txn else ref.update(data)
        except Exception as e:
            if e.__class__.__name__ == "NotFound":  # google.api_core.exceptions.NotFound
                raise KeyError(f"{table} {key} not found") from e
            raise

    def delete(self, table: str, key: Any) -> None:
        ref = self._ref(table, key)
        self.txn.delete(ref) if self.txn else ref.delete()


class _FsTxn(_FsOps, Txn):
    pass


class FirestoreStore(_FsOps, Store):
    remote_bus = True

    def __init__(self, client: Any = None, project: str | None = None, database: str = "(default)"):
        if client is None:
            from google.cloud import firestore

            client = firestore.Client(project=project, database=database)
        super().__init__(client)

    def transaction(self, fn: Callable[[Txn], Any]) -> Any:
        from google.cloud import firestore

        @firestore.transactional
        def run(t):
            return fn(_FsTxn(self.client, t))

        return run(self.client.transaction())

    def insert_event(self, row: dict) -> int:
        seq_ref = self.client.collection(META).document(SEQ_DOC)

        def fn(t: _FsTxn) -> int:
            snap = seq_ref.get(transaction=t.txn)
            n = int((snap.to_dict() or {}).get("n", 0)) + 1 if snap.exists else 1
            t.txn.set(seq_ref, {"n": n})
            t.put("events", {**row, "id": n})
            return n

        return self.transaction(fn)

    def bulk_put(self, table: str, rows: list[dict]) -> None:
        for i in range(0, len(rows), 400):
            batch = self.client.batch()
            for r in rows[i : i + 400]:
                batch.set(self._ref(table, self._pk(table, r)), _encode(table, r))
            batch.commit()

    def clear(self) -> None:
        for t in [*RESET_TABLES, META]:
            refs = [d.reference for d in self.client.collection(t).stream()]
            for i in range(0, len(refs), 400):
                batch = self.client.batch()
                for r in refs[i : i + 400]:
                    batch.delete(r)
                batch.commit()

    def start_listeners(self, callback: Callable[[str, dict], None]) -> Callable[[], None]:
        watches = []
        for table, kind in (("events", "event"), ("approvals", "approval")):
            state = {"first": True}

            def on_snap(_docs, changes, _read_time, kind=kind, state=state):
                if state["first"]:  # initial snapshot = rows that already exist, not news
                    state["first"] = False
                    return
                for ch in changes:
                    if ch.type.name in ("ADDED", "MODIFIED"):
                        try:
                            callback(kind, _decode(ch.document.to_dict()))
                        except Exception:
                            pass

            watches.append(self.client.collection(table).on_snapshot(on_snap))

        def stop() -> None:
            for w in watches:
                try:
                    w.unsubscribe()
                except Exception:
                    pass

        return stop

    def close(self) -> None:
        try:
            self.client.close()
        except Exception:
            pass

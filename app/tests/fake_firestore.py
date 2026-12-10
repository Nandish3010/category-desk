"""In-memory stand-in for google.cloud.firestore.Client, covering what FirestoreStore uses.

Behaviours kept faithful on purpose, so tests catch real bugs: documents are copied in and out, nested
arrays and non-string keys are rejected, update() on a missing doc raises NotFound, transaction writes are
buffered until commit, and reading after writing inside a transaction raises (Firestore rejects that).
on_snapshot listeners get an initial snapshot, then ADDED/MODIFIED/REMOVED changes after each commit.
"""

from __future__ import annotations

import copy
import threading
from types import SimpleNamespace
from typing import Any

from google.api_core.exceptions import NotFound


def _validate(v: Any, in_array: bool = False) -> None:
    if isinstance(v, dict):
        for k, x in v.items():
            if not isinstance(k, str):
                raise ValueError(f"non-string map key {k!r}")
            _validate(x)
    elif isinstance(v, list):
        if in_array:
            raise ValueError("Firestore does not support nested arrays")
        for x in v:
            _validate(x, True)
    elif not (v is None or isinstance(v, (str, int, float, bool))):
        raise ValueError(f"unsupported Firestore value type {type(v).__name__}")


class FakeSnapshot:
    def __init__(self, ref: FakeDocRef, data: dict | None):
        self.reference, self.id, self._data = ref, ref.id, data

    @property
    def exists(self) -> bool:
        return self._data is not None

    def to_dict(self) -> dict | None:
        return copy.deepcopy(self._data)


class FakeDocRef:
    def __init__(self, client: FakeClient, col: str, id_: str):
        self._c, self._col, self.id = client, col, id_

    def get(self, transaction: FakeTransaction | None = None) -> FakeSnapshot:
        if transaction is not None:
            transaction._read()
        return FakeSnapshot(self, self._c._data.get(self._col, {}).get(self.id))

    def set(self, data: dict) -> None:
        self._c._commit([("set", self, data)])

    def update(self, data: dict) -> None:
        self._c._commit([("update", self, data)])

    def delete(self) -> None:
        self._c._commit([("delete", self, None)])


class FakeQuery:
    def __init__(self, client: FakeClient, col: str, filters=(), order=None, limit=None):
        self._c, self._col, self._filters, self._order, self._limit = client, col, tuple(filters), order, limit

    def document(self, id_: str) -> FakeDocRef:
        return FakeDocRef(self._c, self._col, id_)

    def where(self, *args, filter=None, **_kw) -> FakeQuery:  # noqa: A002
        assert filter is not None and filter.op_string == "==", "fake supports where(filter=FieldFilter(f, '==', v))"
        return FakeQuery(self._c, self._col, (*self._filters, filter), self._order, self._limit)

    def order_by(self, field: str, direction: str = "ASCENDING") -> FakeQuery:
        return FakeQuery(self._c, self._col, self._filters, (field, direction == "DESCENDING"), self._limit)

    def limit(self, n: int) -> FakeQuery:
        return FakeQuery(self._c, self._col, self._filters, self._order, n)

    def stream(self, transaction: FakeTransaction | None = None):
        if transaction is not None:
            transaction._read()
        docs = [(i, d) for i, d in self._c._data.get(self._col, {}).items()
                if all(d.get(f.field_path) == f.value for f in self._filters)]  # fmt: skip
        if self._order:
            field, desc = self._order
            docs = [x for x in docs if field in x[1]]  # Firestore drops docs lacking the order_by field
            docs.sort(key=lambda x: x[1][field], reverse=desc)
        if self._limit:
            docs = docs[: self._limit]
        return iter([FakeSnapshot(self.document(i), copy.deepcopy(d)) for i, d in docs])

    def on_snapshot(self, callback):
        watch = SimpleNamespace(cb=callback, col=self._col)
        watch.unsubscribe = lambda: self._c._watches.remove(watch) if watch in self._c._watches else None
        self._c._watches.append(watch)
        initial = [SimpleNamespace(type=SimpleNamespace(name="ADDED"), document=s) for s in self.stream()]
        callback([c.document for c in initial], initial, None)
        return watch


class FakeBatch:
    def __init__(self, client: FakeClient):
        self._c, self._ops = client, []

    def set(self, ref, data):
        self._ops.append(("set", ref, data))

    def update(self, ref, data):
        self._ops.append(("update", ref, data))

    def delete(self, ref):
        self._ops.append(("delete", ref, None))

    def commit(self):
        self._c._commit(self._ops)
        self._ops = []


class FakeTransaction(FakeBatch):
    _max_attempts = 5
    _read_only = False

    def __init__(self, client):
        super().__init__(client)
        self._id = None

    @property
    def in_progress(self) -> bool:
        return self._id is not None

    def _clean_up(self):
        self._ops, self._id = [], None

    def _begin(self, retry_id=None):
        self._id = b"txn"

    def _rollback(self):
        self._clean_up()

    def _commit(self):
        ops, self._ops = self._ops, []
        self._c._commit(ops)
        self._id = None

    def _read(self):
        if self._ops:
            raise RuntimeError("Firestore transactions require all reads to be executed before all writes")

    def commit(self):  # real Transaction.commit is private; guard against misuse
        raise RuntimeError("use firestore.transactional")


class FakeClient:
    def __init__(self):
        self._data: dict[str, dict[str, dict]] = {}
        self._watches: list[Any] = []
        self._lock = threading.RLock()

    def collection(self, name: str) -> FakeQuery:
        return FakeQuery(self, name)

    def batch(self) -> FakeBatch:
        return FakeBatch(self)

    def transaction(self, **_kw) -> FakeTransaction:
        return FakeTransaction(self)

    def close(self):
        pass

    def _commit(self, ops):
        changes: list[tuple[str, str, FakeDocRef, dict | None]] = []
        with self._lock:
            for op, ref, data in ops:  # validate first so a bad op leaves nothing half-written
                if data is not None:
                    _validate(data)
                if op == "update" and ref.id not in self._data.get(ref._col, {}):
                    raise NotFound(f"no document to update: {ref._col}/{ref.id}")
            for op, ref, data in ops:
                col = self._data.setdefault(ref._col, {})
                existed = ref.id in col
                if op == "set":
                    col[ref.id] = copy.deepcopy(data)
                elif op == "update":
                    col[ref.id].update(copy.deepcopy(data))
                elif op == "delete":
                    col.pop(ref.id, None)
                    if existed:
                        changes.append(("REMOVED", ref._col, ref, None))
                    continue
                changes.append(("MODIFIED" if existed else "ADDED", ref._col, ref, col[ref.id]))
            watches = list(self._watches)
        for w in watches:  # outside the lock: callbacks may read the store
            mine = [c for c in changes if c[1] == w.col]
            if mine:
                evs = [SimpleNamespace(type=SimpleNamespace(name=t), document=FakeSnapshot(r, copy.deepcopy(d)))
                       for t, _col, r, d in mine]  # fmt: skip
                w.cb([e.document for e in evs], evs, None)

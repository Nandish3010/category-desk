"""Store selection. STORE=sqlite (default) or STORE=firestore; tests call set_store()."""

from __future__ import annotations

import os
import threading

from .base import Ops, Store, Txn

_store: Store | None = None
_lock = threading.Lock()


def make_store(kind: str | None = None) -> Store:
    kind = (kind or os.environ.get("STORE", "sqlite")).strip().lower()
    if kind == "firestore":
        from .firestore import FirestoreStore

        return FirestoreStore(project=os.environ.get("GOOGLE_CLOUD_PROJECT") or os.environ.get("FIRESTORE_PROJECT") or None)
    from .. import db
    from .sqlite import SQLiteStore

    return SQLiteStore(db.get_path)


def get_store() -> Store:
    global _store
    if _store is None:
        with _lock:
            if _store is None:
                _store = make_store()
    return _store


def set_store(s: Store | None) -> None:
    global _store
    _store = s


__all__ = ["Ops", "Store", "Txn", "get_store", "make_store", "set_store"]

"""Store interface: every read and write of app state goes through here.

Rows are plain dicts. JSON columns (docs, payload, undo, entry, transcript) are decoded objects in
Python on every backend. Filters are equality-only; ordering and limits are applied by the store.
Two backends: SQLiteStore (local, default) and FirestoreStore (Cloud Run, STORE=firestore).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import Any

# table -> columns (same names as the SQLite schema and the Firestore field names)
COLUMNS: dict[str, list[str]] = {
    "counterparties": ["id", "name", "kind", "phone", "language", "org_id"],
    "vendors": ["id", "name", "category"],
    "purchase_orders": ["id", "vendor_id", "items", "qty_ordered", "qty_dispatched", "qty_received", "status",
                        "slot_id", "vehicle_no", "driver_id", "eta"],  # fmt: skip
    "dock_slots": ["id", "date", "start", "end", "po_id"],
    "terms": ["vendor_id", "margin_pct", "credit_days", "moq_units", "promo_funding_pct", "status", "updated_at"],
    "offers": ["id", "vendor_id", "call_id", "margin_pct", "credit_days", "moq_units", "promo_funding_pct", "by", "ts"],
    "brand_applications": ["id", "brand", "category", "docs", "status"],
    "category_metrics": ["subcategory", "week", "sales_inr", "growth_pct", "share_pct"],
    "market_benchmarks": ["subcategory", "market_share_pct", "note"],
    "tasks": ["id", "agent", "counterparty_id", "goal", "status", "created_by", "ts"],
    "approvals": ["id", "kind", "agent", "call_id", "payload", "rule", "status", "note", "ts"],
    "events": ["id", "ts", "call_id", "agent", "type", "title", "payload", "undo", "undone"],
    "memories": ["id", "counterparty_id", "call_id", "ts", "entry"],
    "calls": ["id", "agent", "counterparty_id", "task_id", "mode", "started", "ended", "transcript"],
    "usage": ["id", "call_seconds", "calls"],  # id = YYYY-MM-DD; daily call-minute cap (reservations included)
    "call_leases": ["id", "until"],  # one row per live call (id = call id, until = ISO expiry): the concurrent-call limit
    # relationship building (SPEC section 10): profile per counterparty, history rows the health score is computed
    # from, two-way promises, insights exchanged with vendors, candidate insight signals, leadership meetings
    "relationships": ["id", "address_as", "language", "best_time", "notes", "updated_at"],  # id = counterparty id
    "rel_events": ["id", "counterparty_id", "ts", "kind", "data"],
    "promises": ["id", "counterparty_id", "direction", "text", "due", "status", "call_id", "ts"],
    "insights": ["id", "vendor_id", "direction", "tag", "text", "key", "call_id", "ts"],
    "vendor_signals": ["id", "vendor_id", "scope", "tag", "text"],
    "meetings": ["id", "vendor_id", "purpose", "slot", "status", "call_id", "brief", "ts"],
    # payment disputes with a vendor (invoice-level facts the vendor-facing agents can explain)
    "disputes": ["id", "vendor_id", "invoice_no", "invoice_date", "invoice_amount_inr", "disputed_amount_inr", "reason", "status",
                 "owner", "opened_on", "last_update", "next_step", "next_step_date"],
}  # fmt: skip

from .growth_schema import COLUMNS_G, JSON_G  # noqa: E402
from .supply_schema import COLUMNS_S, JSON_S  # noqa: E402

COLUMNS.update(COLUMNS_G)
COLUMNS.update(COLUMNS_S)

from .perf_schema import COLUMNS_P  # noqa: E402

COLUMNS.update(COLUMNS_P)

from .doc_schema import COLUMNS_D, JSON_D  # noqa: E402

COLUMNS.update(COLUMNS_D)

PKS: dict[str, list[str]] = {
    "terms": ["vendor_id"],
    "category_metrics": ["subcategory", "week"],
    "market_benchmarks": ["subcategory"],
}
JSON_COLS: dict[str, set[str]] = {
    "brand_applications": {"docs"},
    "approvals": {"payload"},
    "events": {"payload", "undo"},
    "memories": {"entry"},
    "calls": {"transcript"},
    "relationships": {"notes"},
    "rel_events": {"data"},
    "meetings": {"brief"},
}
JSON_COLS.update(JSON_G)
JSON_COLS.update(JSON_S)
JSON_COLS.update(JSON_D)
# Tables wiped by clear() (usage and call leases survive a demo reset so /api/reset cannot be used to dodge the daily cap).
RESET_TABLES = [t for t in COLUMNS if t not in ("usage", "call_leases")]


def pk_fields(table: str) -> list[str]:
    return PKS.get(table, ["id"])


def key_values(table: str, key: Any) -> list[Any]:
    """Accept a scalar id, or a dict naming the key fields (as stored in undo snapshots)."""
    if isinstance(key, dict):
        return [key[f] for f in pk_fields(table)]
    return [key]


def doc_id(table: str, key: Any) -> str:
    vals = key_values(table, key)
    if table == "events":
        return f"{int(vals[0]):012d}"
    return "|".join(str(v) for v in vals)


def sort_key(row: dict, fields: list[str]) -> tuple:
    return tuple((row.get(f) is None, row.get(f)) for f in fields)


class Ops(ABC):
    """Read/write primitives; implemented by the store itself (autocommit) and by transactions."""

    @abstractmethod
    def get(self, table: str, key: Any) -> dict | None: ...

    @abstractmethod
    def find(self, table: str, where: dict[str, Any] | None = None, order_by: str | list[str] | None = None,
             desc: bool = False, limit: int | None = None) -> list[dict]: ...  # fmt: skip

    @abstractmethod
    def put(self, table: str, row: dict) -> None:
        """Insert or replace the whole row."""

    @abstractmethod
    def update(self, table: str, key: Any, fields: dict[str, Any]) -> None:
        """Change fields of an existing row (KeyError if missing)."""

    @abstractmethod
    def delete(self, table: str, key: Any) -> None: ...

    def one(self, table: str, where: dict[str, Any] | None = None, order_by: str | list[str] | None = None,
            desc: bool = False) -> dict | None:  # fmt: skip
        rows = self.find(table, where, order_by, desc, limit=1)
        return rows[0] if rows else None

    # ---- undo support: snapshot a row before a write, restore from events.undo ----

    def snapshot(self, table: str, key: Any) -> dict | None:
        row = self.get(table, key)
        if row is None:
            return None
        flds = pk_fields(table)
        return {"table": table, "key": dict(zip(flds, key_values(table, key), strict=True)), "values": row}

    def apply_undo(self, undo: dict) -> None:
        """undo = {"restore": [{table,key,values}], "delete": [{table,key}]}."""
        for item in undo.get("delete", []):
            self.delete(item["table"], item["key"])
        for item in undo.get("restore", []):
            self.put(item["table"], item["values"])


class Txn(Ops):
    """Handle passed to Store.transaction(fn). Do all reads before the first write (Firestore rule)."""


class Store(Ops):
    remote_bus = False  # True when events/approvals reach /ws/events through start_listeners()

    @abstractmethod
    def transaction(self, fn: Callable[[Txn], Any]) -> Any:
        """Run fn(txn) atomically; fn may run more than once (Firestore retries), so keep it free of side effects."""

    @abstractmethod
    def insert_event(self, row: dict) -> int:
        """Insert an events row (without id); returns the new monotonically increasing id."""

    @abstractmethod
    def bulk_put(self, table: str, rows: list[dict]) -> None: ...

    @abstractmethod
    def clear(self) -> None:
        """Delete all rows of every table except usage, and reset the event id counter."""

    def add_usage(self, day: str, seconds: float) -> dict:
        def fn(t: Txn) -> dict:
            cur = t.get("usage", day) or {"id": day, "call_seconds": 0.0, "calls": 0}
            new = {"id": day, "call_seconds": float(cur["call_seconds"] or 0) + seconds, "calls": int(cur["calls"] or 0) + 1}
            t.put("usage", new)
            return new

        return self.transaction(fn)

    def start_listeners(self, callback: Callable[[str, dict], None]) -> Callable[[], None]:
        """Feed callback("event"|"approval", row) for changes made by any instance. Returns a stop function."""
        return lambda: None

    def close(self) -> None:
        pass

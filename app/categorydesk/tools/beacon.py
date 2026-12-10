"""Beacon (Onboarding) tools."""

from __future__ import annotations

from typing import Any

from .. import db, rules
from ..session import CallContext
from ..store import Ops, Txn, get_store
from .common import approval_result, create_approval, refuse, register_applier, tool

STATUSES = ("new", "conditional", "approved", "rejected")


def _app(ident: str, ops: Ops | None = None) -> dict | None:
    ident = ident.strip()
    ops = ops or get_store()
    row = ops.get("brand_applications", ident) or next(
        (a for a in ops.find("brand_applications") if a["brand"].lower() == ident.lower()), None)
    if row:
        row["docs"] = db.jloads(row["docs"], {}) or {}
    return row


@tool()
def get_application(ctx: CallContext, application: str) -> dict[str, Any]:
    """Get a brand's onboarding application: category, status and document states.

    Args:
        application: Application id (APP-PAW) or brand name (PawPure).
    """
    a = _app(application)
    if not a:
        return {"ok": False, "error": f"No application {application}"}
    return {"ok": True, "application": a, "_title": f"get_application {a['brand']}"}


@tool()
def get_doc_checklist(ctx: CallContext, application: str) -> dict[str, Any]:
    """Get the mandatory-document checklist for the brand's category, with received, promised and missing documents.

    Args:
        application: Application id or brand name.
    """
    a = _app(application)
    if not a:
        return {"ok": False, "error": f"No application {application}"}
    items = []
    for d in rules.mandatory_docs(a["category"]):
        val = a["docs"].get(d, "missing")
        items.append({"doc": d, "state": rules.doc_state(val), "value": val})
    return {"ok": True, "brand": a["brand"], "category": a["category"], "checklist": items,
            "missing": [i["doc"] for i in items if i["state"] == "missing"],
            "promised": [i["doc"] for i in items if i["state"] == "promised"],
            "_title": f"get_doc_checklist {a['brand']}"}  # fmt: skip


def _set_doc(ctx: CallContext, application: str, doc: str, value: str, title: str) -> dict[str, Any]:
    a = _app(application)
    if not a:
        return {"ok": False, "error": f"No application {application}"}
    if doc not in rules.mandatory_docs(a["category"]) and doc not in a["docs"]:
        return {"ok": False, "error": f"{doc} is not a document for this category"}

    def run(t: Txn) -> dict | None:
        snap = t.snapshot("brand_applications", a["id"])
        t.update("brand_applications", a["id"], {"docs": {**a["docs"], doc: value}})
        return snap

    snap = get_store().transaction(run)
    return {"ok": True, "brand": a["brand"], "doc": doc, "value": value, "_undo": {"restore": [snap]},
            "_title": f"{title} {a['brand']} {doc}" + (f" ({value})" if value != "received" else "")}  # fmt: skip


@tool(write=True)
def mark_doc_promised(ctx: CallContext, application: str, doc: str, due_date: str, confirmed: bool = False) -> dict[str, Any]:
    """Record that the brand promised to send a document by a date. Read the date back and get a yes first.

    Args:
        application: Application id or brand name.
        doc: Document key, for example fssai_licence.
        due_date: Promised date as YYYY-MM-DD.
        confirmed: True only after the brand said a clear yes to the read-back.
    """
    if not confirmed:
        return refuse()
    return _set_doc(ctx, application, doc, f"promised:{due_date}", "mark_doc_promised")


@tool(write=True)
def mark_doc_received(ctx: CallContext, application: str, doc: str, confirmed: bool = False) -> dict[str, Any]:
    """Record that a document has been received.

    Args:
        application: Application id or brand name.
        doc: Document key, for example fssai_licence.
        confirmed: True only after a clear yes to the read-back.
    """
    if not confirmed:
        return refuse()
    return _set_doc(ctx, application, doc, "received", "mark_doc_received")


def _apply_status(t: Txn, args: dict) -> tuple[dict, str]:
    a = _app(args["application_id"], t)
    snap = t.snapshot("brand_applications", a["id"])
    t.update("brand_applications", a["id"], {"status": args["status"]})
    return {"restore": [snap]}, f"set_onboarding_status {a['brand']} → {args['status']}"


@tool(write=True)
def set_onboarding_status(ctx: CallContext, application: str, status: str, confirmed: bool = False) -> dict[str, Any]:
    """Set the onboarding go/no-go status: conditional, approved or rejected. Missing mandatory documents need manager approval.

    Args:
        application: Application id or brand name.
        status: One of new, conditional, approved, rejected.
        confirmed: True only after a clear yes to the read-back.
    """
    if not confirmed:
        return refuse()
    if status not in STATUSES:
        return {"ok": False, "error": f"status must be one of {', '.join(STATUSES)}"}
    a = _app(application)
    if not a:
        return {"ok": False, "error": f"No application {application}"}
    chk = rules.check_onboarding_status(a["category"], a["docs"], status)
    args = {"application_id": a["id"], "status": status}
    if not chk["ok"]:
        ap = create_approval(ctx, "onboarding_status", ctx.agent,
                             {"args": args, "vendor": a["brand"]}, chk,
                             f"Onboarding {a['brand']} → {status}")  # fmt: skip
        r = approval_result(ap, chk)
        r["_title"] = f"set_onboarding_status {a['brand']} → {status}: approval needed"
        return r
    undo, title = get_store().transaction(lambda t: _apply_status(t, args))
    return {"ok": True, "brand": a["brand"], "status": status, "_undo": undo, "_title": title}


register_applier("onboarding_status")(_apply_status)

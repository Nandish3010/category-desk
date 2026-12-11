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
    if not row:  # the model sometimes passes the counterparty id (BR-02) or the company's full name
        cp = ops.get("counterparties", ident) or next(
            (c for c in ops.find("counterparties") if (c.get("name") or "").lower() == ident.lower()), None)
        name = ((cp or {}).get("name") or "").lower()
        row = next((a for a in ops.find("brand_applications") if name and a["brand"].lower() in name), None)
    if row:
        row["docs"] = db.jloads(row["docs"], {}) or {}
    return row


def application_for(cp: dict) -> dict | None:
    """The onboarding application of this call's counterparty (by brand name or id), or None."""
    for a in get_store().find("brand_applications"):
        if a["brand"].lower() in (cp.get("name") or "").lower() or a["id"] == cp.get("id"):
            return _app(a["id"])
    return None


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


def _set_doc(ctx: CallContext, application: str, doc: str, value: str, title: str, evidence: dict | None = None) -> dict[str, Any]:
    a = _app(application)
    if not a:
        return {"ok": False, "error": f"No application {application}"}
    if doc not in rules.mandatory_docs(a["category"]) and doc not in a["docs"]:
        return {"ok": False, "error": f"{doc} is not a document for this category"}

    def run(t: Txn) -> list[dict | None]:
        snaps = [t.snapshot("brand_applications", a["id"])]
        if evidence:
            snaps.append(t.snapshot("doc_evidence", evidence["id"]))
        t.update("brand_applications", a["id"], {"docs": {**a["docs"], doc: value}})
        if evidence:
            t.update("doc_evidence", evidence["id"], {"status": "recorded"})
        return snaps

    snaps = get_store().transaction(run)
    out: dict[str, Any] = {"ok": True, "brand": a["brand"], "doc": doc, "value": value, "_undo": {"restore": [x for x in snaps if x]},
                           "_title": f"{title} {a['brand']} {doc}" + (f" ({value})" if value != "received" else "")}  # fmt: skip
    if evidence:
        out["evidence"] = {"evidence_id": evidence["id"], "summary": evidence["summary"], "extracted": evidence["extracted"]}
        out["_title"] += f" (verified from the uploaded photo: number ending {evidence['extracted'].get('number_last4', '')})"
    return out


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
    """Record that a document has been received. If the caller uploaded a photo of it on this call, the system's check of that photo decides (a document that failed the check cannot be recorded as received).

    Args:
        application: Application id or brand name.
        doc: Document key, for example fssai_licence.
        confirmed: True only after a clear yes to the read-back.
    """
    if not confirmed:
        return refuse()
    a = _app(application)
    if not a:
        return {"ok": False, "error": f"No application {application}"}
    rows = [r for r in get_store().find("doc_evidence", {"call_id": ctx.call_id}, order_by="ts", desc=True)
            if r["kind"] == "brand_doc" and r["ref_id"] == a["id"] and r["doc"] == doc]
    ev = next((r for r in rows if r["status"] in ("verified", "recorded")), None)
    if rows and ev is None:  # a photo exists and it did not pass: the caller's word cannot replace it
        return {"ok": False, "error": f"The photo uploaded on this call did not pass the check ({rows[0]['summary']}). Do not record this document as "
                                      "received. Explain what is wrong, ask for the correct or current document, or get a promised date.",
                "photo_check": rows[0]["checks"]}  # fmt: skip
    return _set_doc(ctx, application, doc, "received", "mark_doc_received", evidence=ev)


@tool()
def get_dispute(ctx: CallContext, brand: str) -> dict[str, Any]:
    """Get the payment dispute details for a brand so you can explain it: invoice numbers, amounts, dates, the reason, where it stands, who owns it and the next step with its date. Only this brand's own disputes.

    Args:
        brand: Vendor id (V-MUN), brand name (Munchkin Naturals) or counterparty id.
    """
    from .anchor import _vendor
    from .relationship import _same_vendor_or_none

    v = _vendor(brand)
    if not v:
        cp = get_store().get("counterparties", brand.strip())
        v = get_store().get("vendors", cp["org_id"]) if cp and cp.get("org_id") else None
    if not v:
        return {"ok": False, "error": f"No brand {brand}"}
    err = _same_vendor_or_none(ctx, v["id"])
    if err:
        return {"ok": False, "error": err, "rule": "relationship.no_competitor_data"}
    rows = get_store().find("disputes", {"vendor_id": v["id"]}, order_by="opened_on", desc=True)
    open_ = [r for r in rows if r["status"] != "resolved"]
    return {"ok": True, "brand": v["name"], "open_disputes": open_, "resolved_disputes": [r for r in rows if r["status"] == "resolved"],
            "message": "Explain the open dispute in plain words (invoice, amount, reason, where it stands, who owns it, next step and date). "
                       "If they ask for anything not here, say you will find out and revert by a date, and log that promise."
                       if open_ else "No open payment dispute on record for this brand.",
            "_title": f"get_dispute {v['name']}"}  # fmt: skip


def dispute_context(vendor_id: str) -> str:
    """Compact open-dispute facts for the system instruction (so no lookup is needed). The record text is stored data: delimited, cleaned."""
    from .. import untrusted

    rows = [r for r in get_store().find("disputes", {"vendor_id": vendor_id}, order_by="opened_on", desc=True) if r["status"] != "resolved"]
    if not rows:
        return ""
    out = []
    for r in rows:
        out.append(f"- Invoice {untrusted.clean(r['invoice_no'], 30)} of {r['invoice_amount_inr']} rupees dated {r['invoice_date']}; {r['disputed_amount_inr']} rupees in dispute since {r['opened_on']}. "
                   f"Reason: {untrusted.clean(r['reason'], 200)} Status: {untrusted.clean(r['status'], 30)}; owner: {untrusted.clean(r['owner'], 40)}. "
                   f"Last update: {untrusted.clean(r['last_update'], 240)} Next step: {untrusted.clean(r['next_step'], 200)} by {untrusted.clean(r['next_step_date'], 12)}.")
    return ("Open payment dispute(s) with this brand (current; explain in plain words, do not read IDs unless asked):\n"
            + untrusted.block("dispute record", "\n".join(out)))


def _apply_status(t: Txn, args: dict) -> tuple[dict, str]:
    a = _app(args["application_id"], t)
    snap = t.snapshot("brand_applications", a["id"])
    t.update("brand_applications", a["id"], {"status": args["status"]})
    return {"restore": [snap]}, f"set_onboarding_status {a['brand']} → {args['status']}"


@tool(write=True)
def set_onboarding_status(ctx: CallContext, application: str, status: str, confirmed: bool = False) -> dict[str, Any]:
    """Set the onboarding status: new, conditional or rejected. You can NEVER approve a brand: status approved does not change anything, it only files a recommendation for the category manager, who decides. Say "I will recommend approval to my manager today".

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
    if status == "approved":  # the agent only recommends; the category manager decides (approval applies the status)
        if chk["ok"]:
            chk = rules._res(False, "onboarding.manager_approval", "category manager", status,
                             "Only the category manager can approve a brand; the recommendation is filed.")
        ap = create_approval(ctx, "onboarding_status", ctx.agent, {"args": args, "vendor": a["brand"], "recommendation": True}, chk,
                             f"Recommend approval of {a['brand']}")  # fmt: skip
        r = approval_result(ap, chk)
        r["message"] = ("The brand is NOT approved. Your recommendation is filed for the category manager. Tell the caller exactly: "
                        "'I will recommend approval to my manager today'. Do not say it is approved or promise the outcome.")
        r["_title"] = f"set_onboarding_status {a['brand']} → approved: recommendation filed for the manager"
        return r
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

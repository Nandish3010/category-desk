"""POST /api/calls/{call_id}/document: the caller uploads a photo or PDF of a document during a live Beacon or Harbor call.

Gates, in order: demo passcode (skipped in OPEN_DEMO mode) -> the call must be running on this server, and be a Beacon or Harbor call -> size, real file type ->
per-call and per-day upload caps -> one Gemini vision read (docvision.py) -> Python checks -> evidence row + timeline event -> the live
agent is told the result (ctx.inject). The counterparty, application and PO come from the CALL, never from the request, so a caller can
only ever touch their own records. The image is processed in memory and dropped; it is not stored anywhere.
Env: MAX_DOC_UPLOADS_PER_CALL (default 5), MAX_DOC_READS_PER_DAY (default 60)."""

from __future__ import annotations

import asyncio
import logging
import os
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from . import active_calls, docvision, gate
from .session import CallContext
from .store import get_store
from .tools import beacon, common, harbor

log = logging.getLogger("categorydesk.docs")
router = APIRouter()

SUPPORTED_AGENTS = ("beacon", "harbor")


def per_call_cap() -> int:
    try:
        return max(0, int(os.environ.get("MAX_DOC_UPLOADS_PER_CALL", "") or 5))
    except ValueError:
        return 5


async def _read_body(request: Request) -> bytes:
    """The body, refused as soon as it passes the size cap (the Content-Length header is only a hint)."""
    cap = docvision.MAX_BYTES
    try:
        declared = int(request.headers.get("content-length") or 0)
    except ValueError:
        declared = 0
    if declared > cap + 1024:
        raise HTTPException(status_code=413, detail=f"The file is larger than {cap // (1024 * 1024)} MB. Send a smaller photo or PDF.")
    buf = bytearray()
    async for chunk in request.stream():
        buf += chunk
        if len(buf) > cap:
            raise HTTPException(status_code=413, detail=f"The file is larger than {cap // (1024 * 1024)} MB. Send a smaller photo or PDF.")
    return bytes(buf)


def _brand_result(ctx: CallContext, ex: docvision.Extracted) -> dict[str, Any]:
    app = beacon.application_for(ctx.counterparty)
    if not app:
        raise HTTPException(status_code=409, detail="There is no onboarding application for this caller.")
    res = docvision.check_brand_doc(app, ex)
    doc = res["doc"] or ex.doc_type
    info = {"brand": app["brand"], "tail": docvision.tail_for_brand_doc(app, doc) if res["ok"] else ""}
    notice: dict[str, Any] = docvision.agent_notice("brand_doc", res, ex, info)
    if res["ok"]:  # what the agent does after the caller's yes (mock mode runs these; the live model is told the same in words)
        acts: list[tuple[str, dict[str, Any]]] = [("mark_doc_received", {"application": app["brand"], "doc": doc, "confirmed": True})]
        if not docvision.remaining_docs(app, doc):
            acts.append(("set_onboarding_status", {"application": app["brand"], "status": "approved", "confirmed": True}))
        notice["actions"] = acts
    return {"kind": "brand_doc", "ref_id": app["id"], "doc": doc, "result": res, "notice": notice,
            "title": f"Document photo read: {res['summary']}"}


def _challan_result(ctx: CallContext, ex: docvision.Extracted) -> dict[str, Any]:
    from . import preload

    st = get_store()
    cp = ctx.counterparty
    cpo = docvision._norm_po(ex.po_number)
    po = harbor._lookup(ctx, cpo) if cpo else preload.active_po(cp, (ctx.task or {}).get("goal", ""))
    if po is None:  # a PO that is not this caller's looks exactly like one that does not exist
        res = {"ok": False, "status": "failed", "po_id": "", "ordered": 0, "challan_qty": None,
               "checks": [docvision._check("PO number", False, "the PO number on the challan is not an order I can use on this call")],
               "summary": "Challan not accepted. The PO number on the challan is not an order I can use on this call."}
        ref = ""
    else:
        vendor = st.get("vendors", po["vendor_id"])
        res = docvision.check_challan(po, vendor["name"] if vendor else po["vendor_id"], ex)
        ref = po["id"]
    notice: dict[str, Any] = docvision.agent_notice("challan", res, ex, {})
    if res["status"] == "short":
        notice["actions"] = [("flag_short_shipment", {"po_id": ref, "qty_actual": res["challan_qty"], "confirmed": True})]
    elif res["status"] == "verified":
        notice["actions"] = [("update_dispatch", {"po_id": ref, "qty_dispatched": res["challan_qty"], "confirmed": True})]
    return {"kind": "challan", "ref_id": ref, "doc": "delivery_challan", "result": res, "notice": notice,
            "title": f"Challan photo read: {res['summary']}"}


def _process(ctx: CallContext, ex: docvision.Extracted) -> dict[str, Any]:
    out = _brand_result(ctx, ex) if ctx.agent == "beacon" else _challan_result(ctx, ex)
    res = out["result"]
    row = docvision.save_evidence(ctx.call_id, ctx.counterparty["id"], out["kind"], out["ref_id"], out["doc"], res["status"], ex, res)
    common.log_event(ctx.call_id, ctx.agent, "document", out["title"],
                     {"evidence_id": row["id"], "status": res["status"], "extracted": row["extracted"], "checks": res.get("checks", []),
                      "summary": res["summary"]})  # fmt: skip
    out["evidence"] = row
    return out


@router.post("/api/calls/{call_id}/document", dependencies=[Depends(gate.require_visitor)])
async def upload_document(call_id: str, request: Request) -> dict[str, Any]:
    ctx = active_calls.get(call_id)
    if ctx is None:
        raise HTTPException(status_code=404, detail="There is no active call with that id. Start the call first, then upload.")
    want = request.headers.get("x-counterparty")
    if want and want != ctx.counterparty.get("id"):
        raise HTTPException(status_code=403, detail="That call is with someone else.")
    if ctx.agent not in SUPPORTED_AGENTS:
        raise HTTPException(status_code=400, detail="Document photos are read on Beacon (onboarding) and Harbor (inward) calls.")
    data = await _read_body(request)
    mime, err = docvision.validate_upload(data, request.headers.get("content-type"))
    if err:
        raise HTTPException(status_code=415 if "Only" in err or "says it is" in err else 400, detail=err)
    async with ctx.doc_lock:
        if ctx.doc_uploads >= per_call_cap():
            raise HTTPException(status_code=429, detail=f"This call has reached its limit of {per_call_cap()} document photos.")
        if not await asyncio.to_thread(gate.take_generation, "docread", "MAX_DOC_READS_PER_DAY", 60):
            raise HTTPException(status_code=429, detail="The daily limit for document photos has been reached. Try again tomorrow.")
        ctx.doc_uploads += 1
        try:
            raw = await asyncio.wait_for(asyncio.to_thread(docvision.extract_raw, data, mime), docvision.EXTRACT_TIMEOUT_S * 2 + 10)
        except Exception:  # noqa: BLE001  a failed read is an "unreadable" result, not a crashed call
            log.exception("document read failed for call %s", call_id)
            raw = {"readable": False}
        del data
        ex = docvision.parse_extraction(raw)
        out = await asyncio.to_thread(_process, ctx, ex)
        if ctx.inject:
            try:
                await ctx.inject(out["notice"])
            except Exception:  # noqa: BLE001
                log.exception("could not tell the agent about the document on call %s", call_id)
    res = out["result"]
    return {"ok": True, "status": res["status"], "accepted": bool(res["ok"]), "kind": out["kind"], "doc": out["doc"],
            "label": res.get("label") or ("Delivery challan" if out["kind"] == "challan" else "Document"), "summary": res["summary"],
            "checks": res.get("checks", []), "extracted": out["evidence"]["extracted"], "evidence_id": out["evidence"]["id"], "say": out["notice"]["say"],
            "read_back": res.get("read_back"), "uploads_left": max(0, per_call_cap() - ctx.doc_uploads)}

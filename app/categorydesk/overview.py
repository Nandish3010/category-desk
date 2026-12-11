"""GET /api/overview: the manager's command center. Every number is computed from store rows; no data -> null.

Each section is built by its own function and wrapped by _safe(), so one failing section returns an empty list
plus a note in "errors" instead of a 500 for the whole page.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends

from . import clock, readcache, redact, relationships, rules
from .agents import AGENTS
from .growth import GrowthDataNotLoaded
from .growth.calc import inr
from .store import get_store

router = APIRouter()

SEV = {"high": 0, "medium": 1, "low": 2}
DROPPED_AFTER_MIN = 30  # an unended call older than this was dropped
CALL_ISSUE_WINDOW_H = 48  # call issues are looked for in recent calls only
OUTCOME_TYPES = {"tool", "write", "approval", "booking"}  # events that show a call produced something
ACTION_TYPES = {"tool", "write"}  # events counted as "actions done" by an agent
ONBOARDED = {"approved", "onboarded", "listed"}
LATENCY_WATCH_MS = 1500
SUCCESS_ALERT_PCT = 60
RELATIONSHIP_FOCUS_BELOW = 70
FOCUS_CAP = 8
INWARD_WINDOW_DAYS = 90
ORDER_DONE = {"received", "grn_done"}
DEFAULT_IN_FULL_PCT = 98
DEFAULT_OTIF_TARGET_PCT = 90


# ---------------- small helpers ----------------


def _today() -> str:
    return clock.now().date().isoformat()


def _parse(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        d = datetime.fromisoformat(ts)
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=UTC)


def _num(v: Any) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _day_of(ts: str | None) -> str:
    return (ts or "")[:10]


def _kind_agent(cp: dict | None) -> str:
    """Agent that should place a call to this counterparty."""
    if not cp:
        return "anchor"
    kind = cp.get("kind")
    if kind in ("manager", "brand_marketing"):
        return "compass"
    if kind in ("driver", "warehouse"):
        return "harbor"
    return relationships.vendor_agent_for(cp.get("org_id") or "") if cp.get("org_id") else "anchor"


def _open_call(cp: dict | None, agent: str | None = None, label: str = "Open call") -> dict | None:
    if not cp:
        return None
    return {"label": label, "op": "open_call", "agent": agent or _kind_agent(cp), "counterparty_id": cp["id"]}


def _safe(name: str, fn: Callable[[], Any], empty: Any, errors: dict[str, str]) -> Any:
    try:
        return fn()
    except GrowthDataNotLoaded:
        return empty  # the active pack has no growth data: not an error
    except Exception as e:  # noqa: BLE001
        errors[name] = f"{type(e).__name__}: {e}"
        return empty


class _Ctx:
    """Rows read once per request."""

    def __init__(self) -> None:
        st = get_store()
        self.today = _today()
        self.now = clock.now()
        self.cps = {c["id"]: c for c in st.find("counterparties", order_by="id")}
        self.vendors = {v["id"]: v for v in st.find("vendors")}
        self.calls = st.find("calls", order_by="started")
        self.events = st.find("events", order_by="id")
        self.approvals = st.find("approvals", order_by="ts")
        self.call_by_id = {c["id"]: c for c in self.calls}

    def contact_for_vendor(self, vendor_id: str | None) -> dict | None:
        if not vendor_id:
            return None
        return next(
            (
                c
                for c in self.cps.values()
                if c.get("org_id") == vendor_id and c["kind"] in ("brand", "vendor")
            ),
            None,
        )

    def name(self, cp_id: str | None) -> str | None:
        cp = self.cps.get(cp_id or "")
        return cp["name"] if cp else None

    def inward(self) -> dict:
        if getattr(self, "_inward", None) is None:
            self._inward = _inward_stats(self)
        return self._inward

    def vendor_otif_gap(self, vendor_id: str | None) -> str | None:
        """'OTIF 50% vs 90% target' when this vendor is below the inward OTIF target, else None."""
        inw = self.inward()
        for v in inw["vendors"]:
            if v["vendor_id"] == vendor_id and v["below_target"]:
                return f"OTIF {v['otif_pct']:.0f}% vs {inw['target_otif_pct']:.0f}% target"
        return None


def _action(ctx: _Ctx, id_: str, kind: str, severity: str, agent: str | None, title: str, why: str, buttons: list[dict],
            cp: dict | None = None, rule: str | None = None, recommendation: str | None = None, ts: str | None = None,
            due: str | None = None) -> dict:  # fmt: skip
    return {"id": id_, "kind": kind, "severity": severity, "agent": agent, "title": title, "why": why, "rule": rule,
            "recommendation": recommendation, "ts": ts, "due": due, "counterparty_id": cp["id"] if cp else None,
            "counterparty_name": cp["name"] if cp else None, "buttons": [b for b in buttons if b]}  # fmt: skip


# ---------------- actions ----------------


def _approval_actions(ctx: _Ctx) -> list[dict]:
    out = []
    for ap in ctx.approvals:
        if ap["status"] != "pending":
            continue
        payload = ap["payload"] if isinstance(ap["payload"], dict) else {}
        check = payload.get("check") or {}
        args = payload.get("args") or {}
        cp = ctx.contact_for_vendor(payload.get("vendor_id") or args.get("vendor_id"))
        if cp is None and ap.get("call_id") in ctx.call_by_id:
            cp = ctx.cps.get(ctx.call_by_id[ap["call_id"]]["counterparty_id"])
        label = check.get("label") or ap.get("rule")
        agent_name = AGENTS.get(ap["agent"], {}).get("name", ap["agent"])
        out.append(_action(
            ctx, f"approval:{ap['id']}", "approval", "high", ap["agent"], payload.get("summary") or f"Approval {ap['id']}",
            f"{agent_name} needs your OK" + (f" ({label})" if label else ""),
            [{"label": "Approve", "op": "approve", "approval_id": ap["id"]}, {"label": "Reject", "op": "reject", "approval_id": ap["id"]},
             _open_call(cp, ap["agent"])],
            cp, ap.get("rule"), check.get("message"), ap["ts"]))  # fmt: skip
        if payload.get("seeded"):
            out[-1]["sample"] = True
    return out


def _held_booking_actions(ctx: _Ctx) -> list[dict]:
    st = get_store()
    out = []
    for pk in st.find("g_packages", {"status": "verbal_yes"}):
        quote = pk.get("quote") or {}
        hold = quote.get("hold") or {}
        brand = st.get("g_brands", pk["brand_id"]) or {}
        cp = ctx.cps.get(brand.get("mkt_counterparty_id") or "")
        mail = next(iter(st.find("g_outbox", {"package_id": pk["id"]})), None)
        expires = hold.get("hold_expires_ts")
        exp_dt = _parse(expires)
        left_h = (exp_dt - ctx.now).total_seconds() / 3600 if exp_dt else None
        sev = "high" if left_h is not None and left_h < 12 else "medium"
        net = quote.get("net_total_inr")
        name = brand.get("name") or pk["brand_id"]
        why = (
            "Hold expired; slots are about to be released"
            if left_h is not None and left_h <= 0
            else f"Held until {clock.ist(expires)}; the brand has not confirmed by email yet"
            if expires
            else "Held; awaiting the brand's email confirmation"
        )
        link = (mail.get("data") or {}).get("confirm_path") if mail else None
        out.append(_action(
            ctx, f"held_booking:{pk['id']}", "held_booking", sev, "compass",
            f"{name} ad package {pk['id']} held" + (f": {inr(net)}" if net else ""), why,
            [{"label": "Open in Growth", "op": "open_view", "view": "growth"},
             {"label": "Confirm link", "op": "link", "href": link} if link else None, _open_call(cp, "compass")],
            cp, None, None, pk.get("created_ts"), (expires or "")[:10] or None))  # fmt: skip
    return out


def _promise_actions(ctx: _Ctx) -> list[dict]:
    out = []
    for p in get_store().find("promises", {"status": "open"}, order_by="due"):
        if not p.get("due") or p["due"] >= ctx.today:
            continue
        cp = ctx.cps.get(p["counterparty_id"])
        late = (datetime.fromisoformat(ctx.today) - datetime.fromisoformat(p["due"])).days
        ours = p["direction"] == "ours"
        who = cp["name"] if cp else p["counterparty_id"]
        out.append(_action(
            ctx, f"promise:{p['id']}", "overdue_promise", "high" if ours else "medium", _kind_agent(cp),
            f"{'We owe' if ours else 'Owed to us by'} {who}: {p['text']}",
            f"Due {p['due']}, {late} day{'s' if late != 1 else ''} overdue", [_open_call(cp)], cp, None, None, p.get("ts"), p["due"]))  # fmt: skip
    return out


def _call_issue_actions(ctx: _Ctx) -> list[dict]:
    window = ctx.now - timedelta(hours=CALL_ISSUE_WINDOW_H)
    pending_by_call: dict[str, list[dict]] = {}
    for ap in ctx.approvals:
        if ap["status"] == "pending" and ap.get("call_id"):
            pending_by_call.setdefault(ap["call_id"], []).append(ap)
    out = []
    for c in ctx.calls:
        started = _parse(c["started"])
        if not started or started < window:
            continue
        cp = ctx.cps.get(c["counterparty_id"])
        who = cp["name"] if cp else c["counterparty_id"]
        aname = AGENTS.get(c["agent"], {}).get("name", c["agent"])
        call_btn = _open_call(cp, c["agent"])
        if not c.get("ended") and started < ctx.now - timedelta(minutes=DROPPED_AFTER_MIN):
            out.append(_action(ctx, f"call:{c['id']}:dropped", "call_issue", "medium", c["agent"], f"{aname} call with {who} never ended",
                               "Started over 30 minutes ago with no end: the line probably dropped", [call_btn], cp, None, None, c["started"]))  # fmt: skip
        elif c.get("ended") and not c.get("transcript"):
            out.append(_action(ctx, f"call:{c['id']}:empty", "call_issue", "low", c["agent"], f"{aname} call with {who} has no transcript",
                               "The call ended but nothing was captured", [call_btn], cp, None, None, c["ended"]))  # fmt: skip
        if c["id"] in pending_by_call:
            undoable = [
                e for e in ctx.events if e["call_id"] == c["id"] and e.get("undo") and not e.get("undone")
            ]
            undo = {"label": "Undo", "op": "undo", "event_id": undoable[-1]["id"]} if undoable else None
            out.append(_action(ctx, f"call:{c['id']}:escalated", "call_issue", "medium", c["agent"],
                               f"{aname} call with {who} was escalated to you", "The agent hit a playbook limit and sent an approval request",
                               [call_btn, undo], cp, pending_by_call[c["id"]][0].get("rule"), None, c["started"]))  # fmt: skip
    return out


def _dispute_actions(ctx: _Ctx) -> list[dict]:
    horizon = (datetime.fromisoformat(ctx.today) + timedelta(days=2)).date().isoformat()
    out = []
    for d in get_store().find("disputes"):
        nxt = d.get("next_step_date")
        if d["status"] == "resolved" or not nxt or nxt > horizon:
            continue
        cp = ctx.contact_for_vendor(d["vendor_id"])
        vname = (ctx.vendors.get(d["vendor_id"]) or {}).get("name", d["vendor_id"])
        amt = _num(d.get("disputed_amount_inr"))  # a TEXT column on SQLite
        out.append(_action(
            ctx, f"dispute:{d['id']}", "dispute", "high" if nxt < ctx.today else "medium", _kind_agent(cp),
            f"Dispute with {vname}: {d['invoice_no']}" + (f", {inr(amt)} disputed" if amt else ""),
            f"Next step due {nxt}: {d['next_step']}" if d.get("next_step") else f"Next step due {nxt}",
            [_open_call(cp)], cp, None, d.get("next_step") or None, d.get("opened_on"), nxt))  # fmt: skip
    return out


def build_actions(ctx: _Ctx, errors: dict[str, str]) -> list[dict]:
    out: list[dict] = []
    for name, fn in (("approvals", _approval_actions), ("held_bookings", _held_booking_actions), ("promises", _promise_actions),
                     ("call_issues", _call_issue_actions), ("disputes", _dispute_actions), ("supply", _supply_actions)):  # fmt: skip
        out += _safe(f"actions.{name}", lambda fn=fn: fn(ctx), [], errors)
    # within a severity, decisions only the manager can make come first, then money on hold, then the rest (oldest first)
    kind_rank = {"approval": 0, "held_booking": 1, "dispute": 2, "overdue_promise": 3, "call_issue": 4,
                "stockout": 3, "price_gap": 5}
    out.sort(key=lambda a: (SEV[a["severity"]], kind_rank.get(a["kind"], 9), a["ts"] is None, a["ts"] or ""))
    return out


# ---------------- agents ----------------


def _latencies(ctx: _Ctx) -> dict[str, list[list[float]]]:
    """agent -> per-call latency lists, from the 'Call ended' event payloads."""
    out: dict[str, list[list[float]]] = {}
    for e in ctx.events:
        if (
            e["type"] == "call"
            and str(e["title"]).startswith("Call ended")
            and isinstance(e["payload"], dict)
        ):
            vals = [float(x) for x in e["payload"].get("latency_ms") or [] if isinstance(x, int | float)]
            if vals:
                out.setdefault(e["agent"], []).append(vals)
    return out


def _anchor_value() -> dict:
    target = rules.playbook()["negotiation"]["margin_target_pct"]
    agreed = [
        t["margin_pct"]
        for t in get_store().find("terms", {"status": "agreed"})
        if t.get("margin_pct") is not None
    ]
    avg = sum(agreed) / len(agreed) if agreed else None
    return {"label": "Margin won", "display": f"{avg:.1f}%" if avg is not None else None,
            "sub": f"avg agreed margin across {len(agreed)} vendors · target {target:g}%" if agreed else "no agreed terms yet",
            "progress": round(min(1.0, avg / target), 2) if avg is not None and target else None,
            "_below_target": avg is not None and avg < target,
            "_hint": f"Average margin {avg:.1f}% is under the {target:g}% target" if avg is not None and avg < target else None}  # fmt: skip


def _compass_value(ctx: _Ctx) -> dict:
    slots = get_store().find("g_slots")
    if not slots:
        return {
            "label": "Ad revenue booked",
            "display": None,
            "sub": "no ad inventory loaded",
            "progress": None,
        }
    booked = sum(s["sold_price_inr"] or 0 for s in slots if s["status"] == "sold" and s.get("package_id"))
    held = sum(s["sold_price_inr"] or 0 for s in slots if s["status"] == "held" and s.get("package_id"))
    month = ctx.today[:7]
    m_slots = [s for s in slots if s["month"] == month] or slots
    m_sold = sum(s["sold_price_inr"] or 0 for s in m_slots if s["status"] == "sold")
    sold_n = sum(1 for s in m_slots if s["status"] == "sold")
    return {"label": "Ad revenue booked", "display": inr(booked),
            "sub": f"via Compass · {inr(held)} held · {inr(m_sold)} sold this month in total",
            "progress": round(sold_n / len(m_slots), 2) if m_slots else None,
            "_booked": booked, "_held": held}  # fmt: skip


def _inward_rules() -> tuple[float, float]:
    inw = (rules.playbook() or {}).get("inward") or {}
    return (_num(inw.get("in_full_pct")) or DEFAULT_IN_FULL_PCT, _num(inw.get("otif_target_pct")) or DEFAULT_OTIF_TARGET_PCT)


def _mean(vals: list[float]) -> float | None:
    return round(sum(vals) / len(vals), 1) if vals else None


def _delivery_stats(rows: list[dict], in_full: float) -> dict:
    """OTIF = on time AND fill_pct >= in_full, over deliveries that have both fields; null when there are none."""
    ds = [r["data"] for r in rows]
    ot = [bool(d["on_time"]) for d in ds if d.get("on_time") is not None]
    fl = [f for f in (_num(d.get("fill_pct")) for d in ds) if f is not None]
    both = [(bool(d["on_time"]), f) for d in ds if d.get("on_time") is not None and (f := _num(d.get("fill_pct"))) is not None]
    gd = [g for g in (_num(d.get("grn_delay_days")) for d in ds) if g is not None]
    return {
        "otif_pct": round(100 * sum(1 for o, f in both if o and f >= in_full) / len(both), 1) if both else None,
        "on_time_pct": round(100 * sum(ot) / len(ot), 1) if ot else None,
        "fill_pct": _mean(fl), "grn_delay_days": _mean(gd), "deliveries": len(ds),
    }  # fmt: skip


def _order_stats(ctx: _Ctx) -> dict:
    pos = [p for p in get_store().find("purchase_orders", order_by="id") if p["status"] != "draft"]  # drafts are not orders yet
    open_ = [p for p in pos if p["status"] not in ORDER_DONE]
    soon = ctx.now + timedelta(hours=24)

    def due(p: dict) -> bool:
        eta = _parse(p.get("eta"))
        return bool(eta and ctx.now <= eta <= soon)

    def units(rows: list[dict], key: str) -> int:
        return int(sum(_num(p.get(key)) or 0 for p in rows))

    ordered_open = units(open_, "qty_ordered")
    return {
        "open": len(open_), "in_transit": sum(1 for p in pos if p["status"] == "dispatched"),
        "received": len(pos) - len(open_), "due_24h": sum(1 for p in open_ if due(p)),
        "no_driver": sum(1 for p in open_ if p["status"] in ("raised", "dispatched") and not p.get("driver_id")),
        "units_ordered": units(pos, "qty_ordered"), "units_dispatched": units(pos, "qty_dispatched"),
        "units_received": units(pos, "qty_received"),
        "order_fill_pct": round(100 * units(open_, "qty_dispatched") / ordered_open, 1) if ordered_open else None,
    }  # fmt: skip


def _inward_stats(ctx: _Ctx) -> dict:
    in_full, target = _inward_rules()
    cutoff = (datetime.fromisoformat(ctx.today) - timedelta(days=INWARD_WINDOW_DAYS)).date().isoformat()
    rows = [r for r in get_store().find("rel_events", {"kind": "delivery"}) if _day_of(r["ts"]) >= cutoff and isinstance(r["data"], dict)]
    by_vendor: dict[str, list[dict]] = {}
    for r in rows:
        cp = ctx.cps.get(r["counterparty_id"])
        vid = cp.get("org_id") if cp and cp["kind"] in ("brand", "vendor") else None
        if vid:
            by_vendor.setdefault(vid, []).append(r)
    from . import performance  # single source of truth for per-vendor numbers (same function the agents use)

    vendors, pooled = [], []
    for vid in sorted(set(by_vendor) | set(ctx.vendors)):
        sc = performance.vendor_scorecard(vid, today=datetime.fromisoformat(ctx.today).date())
        if sc.get("has_history"):
            o = sc["overall"]
            tgt = sc["targets"]["otif_pct"]
            vendors.append({"vendor_id": vid, "name": sc["vendor"], "otif_pct": o["otif_pct"], "on_time_pct": o["on_time_pct"],
                            "fill_pct": o["fill_rate_pct"], "deliveries": o["pos"], "grn_delay_days": sc["avg_grn_delay_days"],
                            "last_4_weeks_otif_pct": sc["last_4_weeks"]["otif_pct"], "below_target": o["otif_pct"] < tgt,
                            "source": "scorecard"})  # fmt: skip
            pooled.append(o)
        elif vid in by_vendor:
            st = _delivery_stats(by_vendor[vid], in_full)
            vendors.append({"vendor_id": vid, "name": (ctx.vendors.get(vid) or {}).get("name", vid), "otif_pct": st["otif_pct"],
                            "on_time_pct": st["on_time_pct"], "fill_pct": st["fill_pct"], "deliveries": st["deliveries"],
                            "below_target": st["otif_pct"] is not None and st["otif_pct"] < target})  # fmt: skip
    vendors.sort(key=lambda v: (v["otif_pct"] is None, v["otif_pct"] if v["otif_pct"] is not None else 0, v["name"]))
    n = sum(o["pos"] for o in pooled)
    if n:  # headline = PO-weighted over the scorecards of the vendors that have order history
        head = {k: round(sum(o[k] * o["pos"] for o in pooled) / n, 1) for k in ("otif_pct", "on_time_pct", "fill_rate_pct")}
        headline = {"otif_pct": head["otif_pct"], "on_time_pct": head["on_time_pct"], "fill_pct": head["fill_rate_pct"], "grn_delay_days": None, "deliveries": n}
    else:
        vendor_rows = [r for vrows in by_vendor.values() for r in vrows]
        headline = _delivery_stats(vendor_rows, in_full)
    return {**headline, "target_otif_pct": target, "in_full_pct": in_full, "vendors": vendors, "orders": _order_stats(ctx)}


def _harbor_value(ctx: _Ctx) -> dict:
    inw = ctx.inward()
    otif = inw["otif_pct"]
    if otif is None:
        return {"label": "OTIF (on time, in full)", "display": None, "sub": "no deliveries with on-time and fill data in the last 90 days",
                "progress": None, "_inward": inw}  # fmt: skip
    t = inw["target_otif_pct"]
    parts = [f"on time {inw['on_time_pct']:.0f}%" if inw["on_time_pct"] is not None else None,
             f"fill {inw['fill_pct']:.0f}% avg" if inw["fill_pct"] is not None else None,
             f"{inw['deliveries']} deliveries", f"target {t:.0f}%"]  # fmt: skip
    out = {"label": "OTIF (on time, in full)", "display": f"{otif:.0f}%", "sub": " · ".join(p for p in parts if p),
           "progress": round(otif / 100, 2), "_inward": inw}  # fmt: skip
    if otif < t:
        worst = next((v for v in inw["vendors"] if v["below_target"]), None)
        out["_below_target"] = True
        if worst:
            bits = [f"fill {worst['fill_pct']:.0f}%" if worst["fill_pct"] is not None else None,
                    f"on time {worst['on_time_pct']:.0f}%" if worst["on_time_pct"] is not None else None]  # fmt: skip
            out["_hint"] = f"{worst['name']} OTIF {worst['otif_pct']:.0f}% (target {t:.0f}%)" + (": " + ", ".join(b for b in bits if b) if any(bits) else "")
        else:
            out["_hint"] = f"OTIF {otif:.0f}% is below the {t:.0f}% target"
    return out


def _doc_state(v: Any) -> str:
    return str(v.get("status") if isinstance(v, dict) else v)


def _beacon_value() -> dict:
    apps = get_store().find("brand_applications")
    if not apps:
        return {"label": "Brands onboarded", "display": None, "sub": "no applications", "progress": None}
    done = sum(1 for a in apps if a["status"] in ONBOARDED)
    docs = [_doc_state(v) for a in apps for v in (a.get("docs") or {}).values()]
    comp = round(100 * sum(1 for d in docs if d == "received") / len(docs)) if docs else None
    return {"label": "Brands onboarded", "display": f"{done} of {len(apps)}",
            "sub": "applications approved" + (f" · documents {comp}% complete" if comp is not None else ""),
            "progress": round(done / len(apps), 2)}  # fmt: skip


def _value_for(agent_id: str, ctx: _Ctx) -> dict:
    return {"anchor": _anchor_value, "compass": lambda: _compass_value(ctx), "harbor": lambda: _harbor_value(ctx),
            "beacon": _beacon_value}[agent_id]()  # fmt: skip


def _default_cp(agent_id: str, ctx: _Ctx) -> str | None:
    kinds = AGENTS[agent_id]["kinds"]
    st = get_store()
    cands = [c for k in kinds for c in ctx.cps.values() if c["kind"] == k]
    if agent_id == "beacon":
        open_brands = {
            a["brand"].lower() for a in st.find("brand_applications") if a["status"] in ("new", "conditional")
        }
        pref = [
            c
            for c in cands
            if (ctx.vendors.get(c.get("org_id") or "") or {}).get("name", "").lower() in open_brands
        ]
    elif agent_id == "anchor":
        offers = {t["vendor_id"] for t in st.find("terms", {"status": "offer"})}
        pref = [c for c in cands if c.get("org_id") in offers or c["id"] in offers]
    elif agent_id == "harbor":
        pref = [c for c in cands if c["kind"] == "driver"]  # a driver is the natural first inward call
    else:
        pref = []
    pick = (pref or cands or [None])[0]
    return pick["id"] if pick else None


def _is_sample_call(c: dict) -> bool:
    """Seeded demo history (activity_seed ids CALL-ACTnn), not a call anybody placed."""
    return bool(c.get("seeded")) or str(c.get("id", "")).startswith("CALL-ACT")


def _last_call(agent_id: str, ctx: _Ctx, ended_summary: dict[str, str]) -> dict | None:
    rows = [c for c in ctx.calls if c["agent"] == agent_id]
    if not rows:
        return None
    c = rows[-1]
    summary = ended_summary.get(c["id"])
    if not summary:
        mems = get_store().find("memories", {"call_id": c["id"]}, limit=1)
        summary = ((mems[0].get("entry") or {}).get("summary") or None) if mems else None
    return {
        "ts": c["ended"] or c["started"],
        "counterparty_name": ctx.name(c["counterparty_id"]),
        "summary": summary,
        "sample": _is_sample_call(c),
    }


def build_agents(ctx: _Ctx, errors: dict[str, str]) -> list[dict]:
    st = get_store()
    tasks = st.find("tasks")
    lat = _latencies(ctx)
    ended_summary = {e["call_id"]: (e["payload"] or {}).get("summary") for e in ctx.events
                     if e["type"] == "call" and str(e["title"]).startswith("Call ended") and isinstance(e["payload"], dict)
                     and (e["payload"] or {}).get("summary")}  # fmt: skip
    outcome_calls = {
        e["call_id"] for e in ctx.events if e["type"] in OUTCOME_TYPES and not e["undone"] and e["call_id"]
    }
    out = []
    for aid, a in AGENTS.items():

        def build(aid=aid, a=a) -> dict:
            mine = [c for c in ctx.calls if c["agent"] == aid]
            ended = [c for c in mine if c.get("ended")]
            produced = sum(1 for c in ended if c["id"] in outcome_calls)
            success = round(100 * produced / len(ended)) if ended else None
            vals = [v for per_call in lat.get(aid, []) for v in per_call]
            avg_lat = round(sum(vals) / len(vals)) if vals else None
            value = _value_for(aid, ctx)
            pending = sum(1 for ap in ctx.approvals if ap["agent"] == aid and ap["status"] == "pending")
            status, focus = "ok", None
            if pending:
                status, focus = (
                    "watch",
                    f"{pending} approval{'s' if pending != 1 else ''} waiting for your decision",
                )
            if value.pop("_below_target", False):
                status, focus = "watch", value.get("_hint") or focus
            if avg_lat is not None and avg_lat > LATENCY_WATCH_MS:
                status, focus = "watch", f"Average response time is {avg_lat} ms"
            if success is not None and success < SUCCESS_ALERT_PCT:
                status, focus = "alert", f"Only {success}% of ended calls produced an outcome"
            inward = value.pop("_inward", None)
            held = value.pop("_held", None)
            value.pop("_booked", None)
            value.pop("_hint", None)
            if aid == "compass" and held and focus is None:
                focus = f"{inr(held)} of ad slots held, waiting for the brand's email confirmation"
            return {
                "id": aid, "name": a["name"], "role": a["role"], "status": status,
                "calls_today": sum(1 for c in mine if _day_of(c["started"]) == ctx.today and not _is_sample_call(c)),
                "calls_sample": sum(1 for c in mine if _is_sample_call(c)), "calls_total": len(mine),
                "tasks_done": sum(1 for t in tasks if t["agent"] == aid and t["status"] == "done"),
                "tasks_open": sum(1 for t in tasks if t["agent"] == aid and t["status"] != "done"),
                "actions_done": sum(1 for e in ctx.events if e["agent"] == aid and e["type"] in ACTION_TYPES and not e["undone"]),
                "success_rate": success,
                "success_basis": (f"{produced} of {len(ended)} ended calls produced an outcome (tool action, approval or booking)"
                                  if ended else "no ended calls yet"),
                "avg_latency_ms": avg_lat, "latency_calls": len(lat.get(aid, [])),
                "value": value, "last_call": _last_call(aid, ctx, ended_summary), "focus": focus,
                **({"inward": inward} if inward is not None else {}),
                "default_counterparty_id": _default_cp(aid, ctx),
            }  # fmt: skip

        out.append(
            _safe(
                f"agents.{aid}",
                build,
                {"id": aid, "name": a["name"], "role": a["role"], "status": "ok"},
                errors,
            )
        )
    return out


# ---------------- focus ----------------


def _relationship_focus(ctx: _Ctx) -> tuple[list[dict], int]:
    items, at_risk = [], 0
    for cp in ctx.cps.values():
        if cp["kind"] in ("manager", "brand_marketing"):
            continue
        h = relationships.health(cp["id"])
        if h["score"] is None:
            continue
        if h["band"] == "at risk":
            at_risk += 1
        falling = any(d.get("trend") == "falling" for d in h["drivers"])
        if h["band"] != "at risk" and not falling and h["score"] >= RELATIONSHIP_FOCUS_BELOW:
            continue
        why = [f"{d['label']}: {d['display']}" for d in h["drivers"][:2]]
        gap = ctx.vendor_otif_gap(cp.get("org_id")) if cp["kind"] in ("brand", "vendor") else None
        if gap:
            why.append(gap)
        btn = _open_call(cp)
        items.append({"kind": "relationship", "title": f"{cp['name']} relationship at {h['score']}/100", "why": why, "score": h["score"],
                      "agent": btn["agent"], "button": btn, "_sev": 100 - h["score"] + (10 if falling else 0)})  # fmt: skip
    return items, at_risk


def _po_focus(ctx: _Ctx) -> list[dict]:
    st = get_store()
    items = []
    broken: dict[str, int] = {}
    for p in st.find("promises", {"status": "broken"}):
        broken[p["counterparty_id"]] = broken.get(p["counterparty_id"], 0) + 1
    for po in st.find("purchase_orders", order_by="id"):
        if po["status"] in ("received", "grn_done", "draft"):
            continue
        reasons: list[str] = []
        sev = 0
        eta = _parse(po.get("eta"))
        if not po.get("slot_id"):
            reasons.append("no dock slot booked")
            sev += 35
        if eta and (po.get("qty_received") or 0) == 0:
            if eta < ctx.now:
                reasons.append(f"ETA {po['eta']} has passed and nothing is received")
                sev += 40
            elif eta < ctx.now + timedelta(hours=24) and po["status"] == "raised":
                reasons.append(f"arrives within 24 hours but not dispatched yet (ETA {po['eta']})")
                sev += 25
        vendor_cp = ctx.contact_for_vendor(po["vendor_id"])
        if vendor_cp and relationships.health(vendor_cp["id"])["band"] == "at risk":
            reasons.append("vendor relationship is at risk")
            sev += 20
        gap = ctx.vendor_otif_gap(po["vendor_id"])
        if gap:
            reasons.append(gap)
        who = [x for x in (vendor_cp["id"] if vendor_cp else None, po.get("driver_id")) if x]
        nb = sum(broken.get(x, 0) for x in who)
        if nb:
            reasons.append(f"{nb} broken promise{'s' if nb != 1 else ''} from the vendor or driver")
            sev += min(20, 10 * nb)
        if not reasons:
            continue
        target = ctx.cps.get(po.get("driver_id") or "") or vendor_cp
        vname = (ctx.vendors.get(po["vendor_id"]) or {}).get("name", po["vendor_id"])
        btn = _open_call(target, "harbor")
        items.append({"kind": "po", "title": f"{po['id']} ({po['items']}) from {vname} may arrive late", "why": reasons, "score": None,
                      "agent": "harbor", "button": btn, "_sev": sev})  # fmt: skip
    return items


def _growth_focus(ctx: _Ctx) -> list[dict]:
    from .growth import service

    st = get_store()
    plan = service.current_plan()
    split = plan.get("budget_split") or []
    budget = plan.get("budget_inr") or sum(s["budget_inr"] for s in split) or 1
    brands = {b["name"]: b for b in st.find("g_brands")}
    started = {p["brand_id"] for p in st.find("g_packages") if p["status"] in ("verbal_yes", "booked")}
    sku_brand = {k["id"]: k["brand_id"] for k in st.find("g_skus")}
    started |= {
        sku_brand.get(c["sku_id"]) for c in st.find("g_campaigns") if c["status"] == "launched"
    }  # launched campaigns count too
    items = []
    for s in split:
        b = brands.get(s["brand"])
        if not b or b["id"] in started:
            continue
        cp = ctx.cps.get(b.get("mkt_counterparty_id") or "")
        btn = _open_call(cp, "compass") or {"label": "Open in Growth", "op": "open_view", "view": "growth"}
        pct = round(100 * s["budget_inr"] / budget)
        items.append({"kind": "growth", "title": f"Growth plan: {s['brand']} on {s['asset']} not started ({inr(s['budget_inr'])})",
                      "why": [f"{pct}% of the plan budget", f"expected incremental revenue {inr(s['expected_incremental_revenue_inr'])}"],
                      "score": None, "agent": "compass", "button": btn, "_sev": pct})  # fmt: skip
    return items


def _supply_actions(ctx: _Ctx) -> list[dict]:
    from . import supply_overview

    return supply_overview.actions(ctx, _action, _open_call)


def _supply_focus(ctx: _Ctx) -> list[dict]:
    from . import supply_overview

    return supply_overview.focus(ctx, _open_call)


def build_focus(ctx: _Ctx, errors: dict[str, str]) -> tuple[list[dict], int | None]:
    rel_items: list[dict] = []
    at_risk: int | None = None
    try:
        rel_items, at_risk = _relationship_focus(ctx)
    except Exception as e:  # noqa: BLE001
        errors["focus.relationships"] = f"{type(e).__name__}: {e}"
    items = (
        rel_items
        + _safe("focus.pos", lambda: _po_focus(ctx), [], errors)
        + _safe("focus.growth", lambda: _growth_focus(ctx), [], errors)
        + _safe("focus.supply", lambda: _supply_focus(ctx), [], errors)
    )
    items.sort(key=lambda i: -i["_sev"])
    out = []
    for n, i in enumerate(items[:FOCUS_CAP], 1):
        i = {k: v for k, v in i.items() if k != "_sev"}
        out.append({"rank": n, **i})
    return out, at_risk


# ---------------- assembly ----------------

SOURCES = {
    "actions": "Pending approvals, g_packages held awaiting email confirmation, open promises past due, calls (dropped / empty / escalated) and disputes due within 2 days",
    "calls_today": "calls table: rows whose started date is today (UTC), not counting the seeded sample history",
    "success_rate": "Ended calls with at least one non-undone tool, write, approval or booking event, divided by ended calls (events.call_id)",
    "avg_latency_ms": "Mean of the latency_ms lists in the payload of 'Call ended' events (measured on the call websocket)",
    "actions_done": "events of type tool or write for the agent that were not undone",
    "anchor_value": "Average margin_pct of terms with status agreed, against the playbook margin target",
    "compass_value": "g_slots sold or held with a package_id (booked via Compass); month total from g_slots sold this month",
    "harbor_value": "rel_events kind delivery, last 90 days: OTIF = on_time and fill_pct at or above the playbook in_full_pct, over deliveries with both fields",
    "harbor_otif": "Per vendor (counterparty org_id) over the last 90 days: OTIF, mean fill_pct and on-time share of rel_events kind delivery; below_target uses playbook inward.otif_target_pct. Drivers and warehouses are excluded",
    "harbor_fill": "Mean fill_pct and mean grn_delay_days over rel_events kind delivery in the last 90 days; units fill is qty_dispatched over qty_ordered on open purchase orders",
    "harbor_orders": "purchase_orders: open = not received or grn_done; in transit = dispatched; due in 24 h = eta within the next 24 hours and open; no driver = raised or dispatched with no driver_id",
    "beacon_value": "brand_applications with status approved, onboarded or listed; documents received over all documents",
    "stockout": "supply_skus daily units (90 days) forecast with a weekday pattern and trend, against stock on hand and open purchase orders; critical = runs out before an order placed today could land",
    "price_gap": "price_watch competitor prices against our price (playbook pricing.gap_alert_pct), margin if matched with the SKU elasticity guess; urgent = costlier by pricing.urgent_gap_pct or more",
    "focus": "relationships.health() scores, purchase_orders vs dock slots, ETAs, promises, and the current growth plan vs g_packages",
}


def build_overview() -> dict[str, Any]:
    errors: dict[str, str] = {}
    ctx = _Ctx()
    actions = build_actions(ctx, errors)
    agents = build_agents(ctx, errors)
    focus, at_risk = build_focus(ctx, errors)
    slots = _safe("headline.value", lambda: get_store().find("g_slots"), [], errors)
    booked = sum(s["sold_price_inr"] or 0 for s in slots if s["status"] == "sold" and s.get("package_id"))
    held = sum(s["sold_price_inr"] or 0 for s in slots if s["status"] == "held" and s.get("package_id"))
    value_text = (
        f"{inr(booked)} ad revenue booked"
        if booked
        else f"{inr(held)} ad revenue held, awaiting confirmation"
        if held
        else None
    )
    out = {
        "today": ctx.today, "generated_at": ctx.now.isoformat(timespec="seconds"),
        "headline": {"actions": len(actions), "calls_today": sum(a.get("calls_today", 0) for a in agents),
                     "calls_sample": sum(a.get("calls_sample", 0) for a in agents), "value_text": value_text,
                     "at_risk": at_risk},
        "actions": actions, "agents": agents, "focus": focus, "sources": SOURCES,
    }  # fmt: skip
    if errors:
        out["errors"] = errors
    return out


@readcache.cached("overview")
def _overview() -> dict[str, Any]:
    return build_overview()


@router.get("/api/overview")
def overview(full: bool = Depends(redact.full_access)) -> dict[str, Any]:
    return redact.view(_overview(), full)  # no passcode: approval rows say within / outside policy instead of the floor

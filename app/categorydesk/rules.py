"""Playbook checks. Pure Python, no model. Every check returns
{ok, rule, limit, value, message}."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

PLAYBOOK_PATH = Path(__file__).with_name("playbook.yaml")
_cache: dict[str, Any] | None = None


def playbook() -> dict[str, Any]:
    global _cache
    if _cache is None:
        _cache = yaml.safe_load(PLAYBOOK_PATH.read_text())
    return _cache


LABELS = {
    "growth.cross_sell_play": "cross-category play needs manager approval",
    "negotiation.margin_floor_pct": "margin floor {limit}%",
    "negotiation.max_credit_days": "max credit {limit} days",
    "negotiation.moq_ceiling_units": "MOQ ceiling {limit} units",
    "negotiation.promo_funding_target_pct": "promo funding target {limit}%",
    "inward.short_shipment_tolerance_pct": "shortage limit {limit}%",
    "inward.slot_capacity": "one PO per dock slot",
    "onboarding.mandatory_docs": "mandatory documents rule",
    "onboarding.manager_approval": "the category manager's approval",
    "relationship.no_competitor_data": "no competitor data rule",
    "replenishment.po_value_limit_inr": "purchase order value limit of {limit} rupees",
    "replenishment.forecast_tolerance_pct": "forecast order tolerance {limit}%",
    "pricing.manager_review": "price changes need the category manager's OK",
}


def label_for(rule: str, limit: Any = None) -> str:
    """Plain-language rule name, safe to speak aloud (never the rule id)."""
    return LABELS.get(rule, "company policy").format(limit=limit)


def _res(ok: bool, rule: str, limit: Any, value: Any, message: str) -> dict[str, Any]:
    return {"ok": ok, "rule": rule, "label": label_for(rule, limit), "limit": limit, "value": value,
            "message": message}  # fmt: skip


def check_margin(margin_pct: float) -> dict[str, Any]:
    floor = playbook()["negotiation"]["margin_floor_pct"]
    ok = margin_pct >= floor
    msg = (
        f"Margin {margin_pct}% is at or above the floor of {floor}%."
        if ok
        else f"Margin {margin_pct}% is below the floor of {floor}%."
    )
    return _res(ok, "negotiation.margin_floor_pct", floor, margin_pct, msg)


def meets_margin_target(margin_pct: float) -> bool:
    return margin_pct >= playbook()["negotiation"]["margin_target_pct"]


def check_credit_days(days: int) -> dict[str, Any]:
    mx = playbook()["negotiation"]["max_credit_days"]
    ok = days <= mx
    msg = (
        f"Credit of {days} days is within the maximum of {mx} days."
        if ok
        else f"Credit of {days} days exceeds the maximum of {mx} days."
    )
    return _res(ok, "negotiation.max_credit_days", mx, days, msg)


def check_moq(units: int) -> dict[str, Any]:
    ceil = playbook()["negotiation"]["moq_ceiling_units"]
    ok = units <= ceil
    msg = (
        f"MOQ of {units} units is within the ceiling of {ceil}."
        if ok
        else f"MOQ of {units} units exceeds the ceiling of {ceil}."
    )
    return _res(ok, "negotiation.moq_ceiling_units", ceil, units, msg)


def check_promo_funding(pct: float) -> dict[str, Any]:
    target = playbook()["negotiation"]["promo_funding_target_pct"]
    ok = pct >= target
    msg = f"Promo funding {pct}% vs target {target}%."
    return _res(ok, "negotiation.promo_funding_target_pct", target, pct, msg)


def evaluate_offer(margin_pct: float, credit_days: int, moq_units: int, promo_funding_pct: float) -> dict[str, Any]:
    """Hard limits (floor, credit, MOQ) decide `ok`; target margin and promo funding are advisory."""
    hard = [check_margin(margin_pct), check_credit_days(credit_days), check_moq(moq_units)]
    violations = [c for c in hard if not c["ok"]]
    neg = playbook()["negotiation"]
    return {
        "ok": not violations,
        "violations": violations,
        "checks": hard,
        "meets_margin_target": meets_margin_target(margin_pct),
        "margin_target_pct": neg["margin_target_pct"],
        "promo": check_promo_funding(promo_funding_pct),
    }


def short_pct(ordered: int, actual: int) -> float:
    if not ordered:
        return 0.0
    return round((ordered - actual) / ordered * 100, 2)


def check_short_shipment(ordered: int, actual: int) -> dict[str, Any]:
    tol = playbook()["inward"]["short_shipment_tolerance_pct"]
    pct = short_pct(ordered, actual)
    ok = pct <= tol
    msg = (
        f"Shortfall of {pct}% ({actual} of {ordered}) is within the {tol}% tolerance."
        if ok
        else f"Shortfall of {pct}% ({actual} of {ordered}) exceeds the {tol}% tolerance."
    )
    return _res(ok, "inward.short_shipment_tolerance_pct", tol, pct, msg)


def check_slot_free(slot: dict | None) -> dict[str, Any]:
    if slot is None:
        return _res(False, "inward.slot_capacity", 1, None, "No such dock slot.")
    ok = not slot.get("po_id")
    msg = "Slot is free." if ok else f"Slot {slot['start']} is already taken by {slot['po_id']}."
    return _res(ok, "inward.slot_capacity", 1, 0 if ok else 1, msg)


def mandatory_docs(category: str) -> list[str]:
    """Documents needed to onboard a brand in this category: from the active category pack, else the playbook default."""
    from .packs import get_pack

    docs = playbook()["onboarding"]["mandatory_docs"]
    return list(get_pack().compliance_docs.get(category) or docs["default"])


def doc_state(value: str | None) -> str:
    """'received' | 'promised' | 'missing' from a docs-column value."""
    v = value or "missing"
    if v.startswith("promised"):
        return "promised"
    return "received" if v == "received" else "missing"


def check_onboarding_status(category: str, docs: dict[str, str], status: str) -> dict[str, Any]:
    need = mandatory_docs(category)
    states = {d: doc_state(docs.get(d)) for d in need}
    missing = [d for d, s in states.items() if s == "missing"]
    promised = [d for d, s in states.items() if s == "promised"]
    rule = "onboarding.mandatory_docs"
    if status == "approved":
        pending = missing + promised
        ok = not pending
        msg = "All mandatory documents received." if ok else f"Cannot approve: not yet received: {', '.join(pending)}."
        return _res(ok, rule, need, len(pending), msg)
    if status == "conditional":
        ok = not missing
        msg = (
            "Every mandatory document is received or promised."
            if ok
            else f"Conditional approval needs a promise for: {', '.join(missing)}."
        )
        return _res(ok, rule, need, len(missing), msg)
    return _res(True, rule, need, 0, "No document rule applies to this status.")


SAFE_INSIGHT_SCOPES = ("own", "category")


def check_no_competitor_data(scope: str, text: str = "", other_names: list[str] | None = None) -> dict[str, Any]:
    """Playbook rule relationship.no_competitor_data: only the vendor's own numbers or anonymised category
    aggregates may be shared with a vendor; never another brand's data, margins or prices."""
    rule = "relationship.no_competitor_data"
    if not playbook().get("relationship", {}).get("no_competitor_data", True):
        return _res(True, rule, False, scope, "Rule disabled.")
    if scope not in SAFE_INSIGHT_SCOPES:
        return _res(False, rule, True, scope, f"Insight scope '{scope}' is not the vendor's own data or an anonymised category trend.")
    low = text.lower()
    for n in other_names or []:
        if n and n.lower() in low:
            return _res(False, rule, True, n, f"Insight names another brand ({n}).")
    return _res(True, rule, True, scope, "Own or anonymised category data.")

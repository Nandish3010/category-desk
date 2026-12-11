"""Public-dashboard redaction: the read-only console is open to anyone, but the playbook limits behind it are not.

Without a valid demo passcode, anything the console reads (GET /api/state, /api/overview, /api/relationships*, /api/growth/*,
/api/supply and the /ws/events stream) is passed through public(): rule checks lose their numeric limit and value and read
"Within policy" / "Outside policy" instead, the keys that hold a floor, a walk-away price or a rate card are dropped, and free
text that quotes one is rewritten. With a valid passcode (or when no passcode is configured, as in local development) the full
detail is served unchanged.

This is a view filter, not a security boundary for the model: guard.py and the tools already keep these numbers away from
vendor- and brand-facing calls. Here it is the same rule for the judge who has not been given the passcode.
"""

from __future__ import annotations

import re
from typing import Any

from fastapi import Header, Request, Response

from . import gate, guard

# Keys whose value is a floor, a walk-away price, a rate card, or something that gives one away (floor = opening price x (1 - max discount)).
PRIVATE_KEYS = set(guard._PRIVATE_KEYS) | {"walk_away", "list_total_inr", "max_discount_pct", "margin_target_pct", "suggested_counter_discount_pct"}

PUBLIC_LABELS = {
    "negotiation.margin_floor_pct": "margin policy",
    "negotiation.max_credit_days": "credit terms policy",
    "negotiation.moq_ceiling_units": "MOQ policy",
    "negotiation.promo_funding_target_pct": "promo funding policy",
    "inward.short_shipment_tolerance_pct": "shortage policy",
    "inward.slot_capacity": "dock slot rule",
    "replenishment.po_value_limit_inr": "purchase order value policy",
    "replenishment.forecast_tolerance_pct": "forecast order policy",
    "adsales.rate_card_floor": "ad price policy",
}
# Rules whose message carries no policy number: shown as they are.
KEEP_MESSAGE = {"onboarding.mandatory_docs", "onboarding.manager_approval", "relationship.no_competitor_data", "pricing.manager_review",
                "growth.cross_sell_play"}  # fmt: skip
OUTSIDE = "Outside policy: needs the category manager's approval."
WITHIN = "Within policy."

_MAX_DISCOUNT = re.compile(r";?\s*the most we can give alone is\s*[\d.]+\s*%", re.I)  # max discount = floor in disguise


def text(s: str) -> str:
    """Free text with any quoted floor, walk-away price or rate card rewritten (the patterns the model-facing scrub uses, plus one more)."""
    return guard.scrub_text(_MAX_DISCOUNT.sub("", s))


def _is_check(d: dict) -> bool:
    return "rule" in d and "ok" in d and ("limit" in d or "value" in d)


def _check(d: dict) -> dict:
    rule = str(d.get("rule") or "")
    if rule in KEEP_MESSAGE:
        return d
    out = {k: v for k, v in d.items() if k not in ("limit", "value", "message", "label")}
    out.update(label=PUBLIC_LABELS.get(rule) or d.get("label") or "company policy", limit=None, value=None,
               message=WITHIN if d.get("ok") else OUTSIDE)  # fmt: skip
    return out


def public(obj: Any) -> Any:
    """A copy of obj (JSON-like) that is safe to show without the passcode."""
    if isinstance(obj, dict):
        if _is_check(obj):
            obj = _check(obj)
        return {k: public(v) for k, v in obj.items() if k not in PRIVATE_KEYS}
    if isinstance(obj, list):
        return [public(x) for x in obj]
    if isinstance(obj, str):
        return text(obj)
    return obj


def full_access(request: Request, response: Response, x_demo_passcode: str | None = Header(default=None)) -> bool:
    """FastAPI dependency: True when this reader may see the policy numbers (valid passcode, or no passcode configured).

    A passcode that was sent but is wrong is answered with X-Passcode-Invalid, so the console can drop a stale saved one."""
    if gate.is_authorized(request, x_demo_passcode):
        return True
    if (x_demo_passcode or "").strip():
        response.headers["X-Passcode-Invalid"] = "1"
    return False


def view(data: Any, full: bool) -> Any:
    return data if full else public(data)

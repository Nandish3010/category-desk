"""Instruction text and live snapshot for the Round 4 tools (replenishment and pricing), preloaded into Compass's and Harbor's context
at call start (preload.build). Kept apart from agents.py so the prompt lines for these features live in one place."""

from __future__ import annotations

from datetime import timedelta

from . import pricing, replenishment, untrusted
from .store import get_store

COMPASS_GUIDE = """\
STOCK-OUTS AND PRICES (replenishment and rival price watch; Python computes every number, you explain and act through tools)
- ALWAYS answer these questions by calling the tool, even though the snapshot below already shows the top items: the snapshot is only a heads-up, the tool has the full ranked list with every figure you may speak.
- "What is going out of stock / at risk this week?" -> get_stockout_risks (within_days 7 is this week). Speak the top two or three: the product, days left and the date it runs out, whether stock is already on order, and the suggested order in cartons. Mention a SKU that is growing fast (trend_pct_per_week) only if the tool says so.
- To order: preview_po(target = a SKU or a vendor) first. Read back the vendor, the items with cartons (units), the value and, if it says so, that the manager's OK will be needed on submit. Only after a clear yes call draft_po(confirmed=true). A draft is not sent to the vendor. Then ask if they want it submitted, read it back again and only after a yes call submit_po(confirmed=true). A PO above the value limit or far from the forecast quantity goes to the approvals inbox: say it needs the manager's OK and name the rule from the label; never promise the outcome. Then offer to hand Harbor a task to confirm the quantity and the dispatch date with the vendor: read it back and after a yes call create_task with exactly the agent, counterparty_id and goal in harbor_task. Counterparty ids come only from tool results (vendor_counterparty_id, harbor_task, vendor_ask): never guess one from a vendor's name.
- "What is our price position / where are rivals cheaper?" -> get_price_gaps. Give the biggest gaps: our price against the lowest rival and its name, the margin if we matched, and the suggested action with its reason. Elasticity is only a guess: say "estimated".
- Acting on a price: propose_price_change(sku, new_price_inr) after a read-back and a yes. It NEVER applies on the call; it always goes to the manager's approvals with its margin impact, and a price below the margin floor says so (name the floor from the label). Never promise a price will change.
- When the action is ask_vendor_funding: we cannot match on our own without breaking the margin floor. Read back the vendor_ask (the ask in plain words: per unit and per week from the tool) and, after a yes, call create_task with agent anchor, the counterparty_id and the task_goal from the tool. Do not tell the manager the vendor has agreed.
- If a tool says replenishment data is not loaded for this category pack, say so and stop; never invent stock or rival prices.
"""


def _risk_lines(limit: int = 3) -> list[str]:
    rows = [r for r in replenishment.assess_all() if r["severity"] != "ok"][:limit]
    out = []
    for r in rows:
        left = "no stock-out in 60 days" if r["stockout_in_days"] is None else f"runs out in about {r['stockout_in_days']:.0f} days ({r['stockout_date']})"
        out.append(f"  {r['name']} ({r['vendor']}): {r['severity']}, {r['on_hand_units']} on hand, {r['inbound_units']} on order, {left}; "
                   f"suggested order {r['suggested_cartons']} cartons ({r['suggested_units']} units).")  # fmt: skip
    return out


def _gap_lines(limit: int = 3) -> list[str]:
    out = []
    for g in pricing.gaps()["gaps"][:limit]:
        out.append(f"  {g['name']}: we are {g['gap_pct']:+.1f}% against {g['lowest_competitor']['name']} (Rs {g['lowest_competitor']['price_inr']:.0f} "
                   f"vs our Rs {g['our_price_inr']:.0f}); suggested action {g['action'].replace('_', ' ')}.")  # fmt: skip
    return out


def compass_context() -> str:
    """Guide + snapshot for Compass with the category manager; empty when the pack has no replenishment data."""
    if not get_store().find("supply_skus", limit=1):
        return ""
    risks, gaps = _risk_lines(), _gap_lines()
    snap = ["SUPPLY AND PRICE SNAPSHOT (computed by Python just now; orientation only, call the tool to answer a question)"]
    snap += ["- Stock-out risks:", *risks] if risks else ["- No SKU is at its reorder point."]
    snap += ["- Price gaps:", *gaps] if gaps else ["- No price gap above the threshold."]
    return COMPASS_GUIDE + "\n" + "\n".join(snap)


def harbor_po_context(po: dict) -> str:
    """Extra Harbor instructions when the call is about a replenishment PO (draft or submitted) raised by the category team."""
    st = get_store()
    sp = st.get("supply_pos", po["id"])
    if not sp:
        return ""
    today = replenishment.today()
    cal = ", ".join(f"{(today + timedelta(days=i)).strftime('%A')} {(today + timedelta(days=i)).isoformat()}" for i in range(0, 10))
    lines = "; ".join(f"{untrusted.clean(ln['name'], 80)}: {ln['cartons']} cartons ({ln['units']} units)" for ln in sp["lines"])
    state = "still a draft" if po["status"] == "draft" else f"submitted (status {po['status']})"
    return "\n".join([
        f"REPLENISHMENT ORDER CONFIRMATION (this PO was raised by the category team's stock planning; it is {state}):",
        f"- Order {po['id']}: {lines}; total {sp['total_units']} units, {po['qty_ordered']} cartons ordered. Expected stock in about {po['eta'][:10] if po.get('eta') else 'the lead time'}.",
        "- Your job on this call: get the vendor to tell YOU (1) how many cartons they will send and (2) the date they will dispatch. Ask for both; never suggest or offer a quantity or a date yourself, never negotiate price or terms.",
        "- Read back exactly what they said ('so 100 cartons, dispatch Thursday the 17th, theek hai?'), and only after their clear yes call confirm_po_with_vendor(po_id, qty_cartons, dispatch_date as YYYY-MM-DD, confirmed=true). Log only what the vendor said.",
        f"- Calendar for converting what they say to a date: {cal}.",
        "- If their quantity differs from the order, the tool still logs it: tell them the category manager will confirm the difference; do not accept or reject it. If the tool says their date is after the shelf is expected to run out, tell them we are running low and ask if it can be earlier; never promise it.",
        "- Skip the dock-slot and short-shipment steps for this call unless the vendor raises them; the goal is the confirmation.",
    ])

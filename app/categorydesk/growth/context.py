"""Compact snapshot preloaded into Compass's instruction at call start (saves lookup calls and latency)."""

from __future__ import annotations

from typing import Any

from . import NOT_LOADED_MESSAGE, GrowthDataNotLoaded, calc, prompts


def category_snapshot(d: calc.Data, pending_approvals: int = 0, new_apps: list[str] | None = None) -> str:
    sub = d.settings.get("focus_subcategory", "treats")
    tr = calc.subcategory_trend(d, sub)
    movers = []
    for s in d.skus:
        t = calc.sku_trend(s)
        movers.append((t["last4_inr"] - t["prior4_inr"], t["mom_pct"], s))
    movers.sort(key=lambda x: x[0])
    down = [f"{m[2]['name']} ({m[1]:+.0f}%)" for m in movers[:3] if m[0] < 0]
    up = [f"{m[2]['name']} ({m[1]:+.0f}%)" for m in reversed(movers[-3:]) if m[0] > 0]
    inv = calc.inventory_summary(d, d.today.strftime("%Y-%m"))
    lines = [
        "CATEGORY SNAPSHOT (computed by Python just now; you may quote it without a tool call)",
        f"- {sub.capitalize()}: {calc.inr(tr['last4_inr'])} in the last 4 weeks vs {calc.inr(tr['prior4_inr'])} in the 4 before "
        f"({tr['mom_pct']:+.1f}% month on month). Run rate {calc.inr(tr['run_rate_inr'])} a week against "
        f"{calc.inr(tr['prior_avg_weekly_inr'])} before the dip.",
    ]
    for g in d.gaps:
        lines.append(f"- Gap: {g['subcategory'].replace('_', ' ')}: our share {g['our_share_pct']}% vs market {g['market_share_pct']}%.")
    if down:
        lines.append("- Biggest sales drops (4 weeks vs previous 4): " + "; ".join(down) + ".")
    if up:
        lines.append("- Biggest gains: " + "; ".join(up) + ".")
    budget = d.settings.get("month_budget_inr")
    if budget:
        lines.append(f"- Growth budget this month: {calc.inr(budget)}, unspent.")
    lines.append(f"- Unsold ad inventory this month: {inv['unsold']} of {inv['total_slots']} slots, {inv['unsold_value_text']} at rate card; "
                 f"booked so far {calc.inr(inv['booked_revenue_inr'])}.")
    lines.append(f"- Approvals pending: {pending_approvals}. New brand applications: {', '.join(new_apps) if new_apps else 'none'}.")
    return "\n".join(lines)


def brand_snapshot(d: calc.Data, brand: dict, contact_name: str) -> str:
    scored = calc.marketability_all(d)
    m = calc.marketability_brand(d, brand, scored)
    rows = calc.roi_rows(d, brand)
    tot = calc.agg_roi([r for r in d.history if r["brand_id"] == brand["id"]], calc.avg_margin_pct(d, brand["id"]))
    unspent = max(0, (brand["coop_budget_inr"] or 0) - (brand["coop_spent_inr"] or 0))
    ranked = [r for r in calc.best_assets(d, brand) if r["unsold_slots"] > 0]
    pick = next((p for p in calc.pick_brands(d) if p["brand_id"] == brand["id"]), {})
    pr = calc.classify_brand(d, brand)
    lines = [
        f"BRAND SNAPSHOT: {brand['name']}, you are speaking with {contact_name}. Computed by Python just now; you may quote it.",
        f"- Marketability {m['score']} (grade {m['grade']}); best SKU {m['best_sku']['name']}; brand sales {m['sales_mom_pct']:+.1f}% month on month.",
    ]
    if tot["spend_inr"]:
        lines.append(f"- Six-month ad history with us: spend {calc.inr(tot['spend_inr'])}, incremental ROAS {tot['incremental_roas']}x blended (raw {tot['roas']}x), "
                     f"CAC {calc.inr_full(tot['cac_inr'])}.")  # fmt: skip
        for r in rows[:2]:
            lines.append(f"  Best: {r['asset']} {r['incremental_roas']}x incremental ({r['roas']}x raw), CAC {calc.inr_full(r['cac_inr'])}, payback {r['payback_days']} days.")
        w = [r for r in rows if r["incremental_roas"] < 1.5 and r["spend_inr"] >= 60_000]
        for r in w[:2]:
            lines.append(f"  Weak: {r['asset']} only {r['incremental_roas']}x incremental ({r['roas']}x raw) on {calc.inr(r['spend_inr'])}.")
    else:
        lines.append("- No ad history with us yet; use category benchmarks and say so.")
    lines.append(f"- Unspent co-marketing budget {calc.inr(unspent)}. Moment: {brand.get('moment') or 'none flagged'}.")
    if ranked:
        lines.append("- Unsold placements that suit them: " + "; ".join(f"{r['asset']} ({r['unsold_slots']} slots, {r['incremental_roas']}x)" for r in ranked[:4]) + ".")
    lines.append(f"- BRAND TYPE: {pr['type']} ({'; '.join(pr['reasons'])}). Pitch style: {pr['pitch_style']}")
    lines.append("- Prices come from build_asset_package (opening price, target price) and quote_package. You are not told any lower limit; do not guess one.")
    if pick.get("suggested_budget_inr"):
        lines.append(f"- Suggested package budget: {calc.inr(pick['suggested_budget_inr'])}. Pipeline stage: {pick.get('pipeline_stage')}.")
    return "\n".join(lines)


def context_for(counterparty: dict, task: dict | None) -> str:
    """Extra instruction text for Compass: how to work, plus a live snapshot. Called by agents.system_instruction."""
    from ..store import get_store
    from . import service

    try:
        d = service.load()
    except GrowthDataNotLoaded:
        return NOT_LOADED_MESSAGE + " Tell the person this on the first turn, then offer what you can still do: category metrics, assortment gaps, brand applications and tasks for the team."
    if counterparty.get("kind") == "brand_marketing":
        brand = calc.resolve_brand(d, counterparty.get("org_id") or counterparty.get("id") or "")
        contact = (counterparty.get("name") or "").split("(")[-1].rstrip(")") or counterparty.get("name")
        snap = brand_snapshot(d, brand, contact) if brand else ""
        return f"{prompts.PITCH_GUIDE}\n{snap}"
    st = get_store()
    pending = len(st.find("approvals", {"status": "pending"}))
    apps = [a["brand"] for a in st.find("brand_applications", {"status": "new"})]
    return f"{prompts.MANAGER_GUIDE}\n{category_snapshot(d, pending, apps)}"


def goal_for(counterparty: dict) -> str | None:
    if counterparty.get("kind") == "brand_marketing":
        return prompts.PITCH_GOAL.format(brand=(counterparty.get("name") or "the brand").split(" marketing")[0])
    return None


def brief(d: calc.Data) -> dict[str, Any]:
    return {"settings": d.settings}

"""Compass (Category Lead) tools."""

from __future__ import annotations

from typing import Any

from .. import db
from ..growth import cross, service
from ..session import CallContext
from ..store import get_store
from . import common
from .common import approval_row, refuse, tool

VALID_AGENTS = ("beacon", "anchor", "harbor", "compass")


@tool()
def get_category_metrics(ctx: CallContext, subcategory: str = "") -> dict[str, Any]:
    """Get weekly sales, growth and share for the category, per subcategory (latest four weeks).

    Args:
        subcategory: Optional subcategory id from the category pack; empty returns all.
    """
    rows = get_store().find("category_metrics", {"subcategory": subcategory} if subcategory else None,
                            order_by=["subcategory", "week"])  # fmt: skip
    subs: dict[str, dict] = {}
    for r in rows:
        s = subs.setdefault(r["subcategory"], {"subcategory": r["subcategory"], "weeks": []})
        s["weeks"].append({k: r[k] for k in ("week", "sales_inr", "growth_pct", "share_pct")})
    for s in subs.values():
        s["latest_week"] = s["weeks"][-1]["week"]
        s["latest_growth_pct"] = s["weeks"][-1]["growth_pct"]
        s["latest_share_pct"] = s["weeks"][-1]["share_pct"]
    return {"ok": True, "subcategories": list(subs.values()), "_title": f"get_category_metrics {subcategory or 'all'}"}


@tool()
def find_assortment_gaps(ctx: CallContext) -> dict[str, Any]:
    """Find subcategories where our share is well below the market benchmark (assortment gaps)."""
    st = get_store()
    rows = []
    for b in st.find("market_benchmarks"):
        latest = st.one("category_metrics", {"subcategory": b["subcategory"]}, order_by="week", desc=True)
        if latest:
            rows.append({"subcategory": b["subcategory"], "market_share_pct": b["market_share_pct"], "note": b["note"],
                         "our_share_pct": latest["share_pct"], "growth_pct": latest["growth_pct"]})  # fmt: skip
    gaps = []
    for r in rows:
        gap = round(r["market_share_pct"] - r["our_share_pct"], 1)
        if gap >= 5:
            gaps.append({**r, "gap_pts": gap})
    gaps.sort(key=lambda g: -g["gap_pts"])
    apps = [{k: a[k] for k in ("id", "brand", "category", "status")}
            for a in st.find("brand_applications", {"status": "new"})]
    return {"ok": True, "gaps": gaps, "open_brand_applications": apps, "_title": "find_assortment_gaps"}


@tool()
def list_brand_applications(ctx: CallContext, status: str = "") -> dict[str, Any]:
    """List brand applications with their document states.

    Args:
        status: Optional status filter: new, conditional, approved, rejected.
    """
    rows = get_store().find("brand_applications", {"status": status} if status else None)
    for r in rows:
        r["docs"] = db.jloads(r["docs"], {}) or {}
    return {"ok": True, "applications": rows, "_title": f"list_brand_applications {status}".strip()}


@tool(write=True)
def create_task(ctx: CallContext, agent: str, counterparty_id: str, goal: str, confirmed: bool = False) -> dict[str, Any]:
    """Delegate a task to another agent (it will call the counterparty). Read it back and get a yes first.

    Args:
        agent: Agent to delegate to: beacon, anchor or harbor.
        counterparty_id: Counterparty id to call, for example PAWPURE.
        goal: One-sentence goal for the call.
        confirmed: True only after the manager said a clear yes to the read-back.
    """
    if not confirmed:
        return refuse()
    if agent not in VALID_AGENTS:
        return {"ok": False, "error": f"agent must be one of {', '.join(VALID_AGENTS)}"}
    if not get_store().get("counterparties", counterparty_id):
        return {"ok": False, "error": f"No counterparty {counterparty_id}"}
    tid = db.new_id("TSK")
    get_store().put("tasks", {"id": tid, "agent": agent, "counterparty_id": counterparty_id, "goal": goal,
                              "status": "open", "created_by": ctx.agent, "ts": db.now()})  # fmt: skip
    return {"ok": True, "task_id": tid, "agent": agent, "counterparty_id": counterparty_id,
            "_undo": {"delete": [{"table": "tasks", "key": {"id": tid}}]},
            "_title": f"create_task {agent} → {counterparty_id}: {goal[:60]}"}  # fmt: skip


@tool()
def list_approvals(ctx: CallContext, status: str = "pending") -> dict[str, Any]:
    """List approvals awaiting (or having had) the manager's decision.

    Args:
        status: pending, approved or rejected; default pending.
    """
    rows = [approval_row(r) for r in get_store().find("approvals", {"status": status}, order_by="ts")]
    return {"ok": True, "approvals": rows, "_title": f"list_approvals {status}"}


@tool(write=True)
def decide_approval(ctx: CallContext, approval_id: str, decision: str, note: str = "", confirmed: bool = False) -> dict[str, Any]:
    """Approve or reject a held action; approving applies it. Read the decision back and get a yes first.

    Args:
        approval_id: Approval id such as APR-1A2B3C.
        decision: approve or reject.
        note: Optional note from the manager.
        confirmed: True only after the manager said a clear yes to the read-back.
    """
    if not confirmed:
        return refuse()
    r = common.decide_approval_row(approval_id, decision, note, ctx=ctx)
    if r.get("ok"):
        r = {"ok": True, "approval_id": approval_id, "status": r["approval"]["status"], "applied": r["applied"]}
        r["_event_type"] = "tool"  # decide_approval_row already logged the write/rejection event
    return r


# ---------------- growth: plans, ROI, marketability (SPEC section 10; maths in growth/calc.py) ----------------


@tool()
def growth_plan(ctx: CallContext, subcategory: str, budget_inr: int, horizon_weeks: int = 4) -> dict[str, Any]:
    """Build a full growth plan for a subcategory: target, levers, SKUs to push, budget split by placement (by incremental ROAS), expected revenue and margin, risks and vendor asks. Call this first for any 'what should we do / I have X rupees' question.

    Args:
        subcategory: A subcategory id from the category pack (for example the one the manager names).
        budget_inr: Budget in rupees, for example 500000 for five lakh.
        horizon_weeks: Weeks the push runs; default 4.
    """
    r = service.growth_plan(subcategory, int(budget_inr), int(horizon_weeks))
    if r.get("ok"):
        r["_title"] = f"growth_plan {r['subcategory']} {r['budget_text']} / {r['horizon_weeks']} weeks"
    return r


@tool()
def product_push_candidates(ctx: CallContext, subcategory: str) -> dict[str, Any]:
    """Rank the SKUs worth pushing in a subcategory, each with a push score and reasons; SKUs with too little stock are listed as blocked.

    Args:
        subcategory: A subcategory id from the category pack (for example the one the manager names).
    """
    return service.push_candidates(subcategory)


@tool()
def marketability(ctx: CallContext, target: str) -> dict[str, Any]:
    """Score how marketable a SKU or a brand is (0-100) from demand, margin, rating, repeat, content, price competitiveness and stock, with every driver shown.

    Args:
        target: A SKU id or name (for example PAW-T1) or a brand name (for example PawPure).
    """
    return service.marketability(target)


@tool()
def asset_roi(ctx: CallContext, brand: str = "", asset: str = "") -> dict[str, Any]:
    """Return ROAS, incremental ROAS, CAC and payback from past campaigns, per brand and platform asset. Filter by brand, asset or both; empty returns everything.

    Args:
        brand: Optional brand name, for example PawPure.
        asset: Optional asset such as homepage_banner, sponsored_search, whatsapp_broadcast, push_notification, email.
    """
    return service.asset_roi(brand, asset)


@tool()
def best_assets_for(ctx: CallContext, brand: str) -> dict[str, Any]:
    """Rank all platform assets for one brand by its own incremental ROAS (category benchmark where it has no history), with unsold slot counts.

    Args:
        brand: Brand name, for example PawPure.
    """
    return service.best_assets_for(brand)


# ---------------- ad sales to brands ----------------


@tool()
def asset_inventory(ctx: CallContext, month: str = "") -> dict[str, Any]:
    """Show this month's platform ad inventory per asset: slots, sold vs unsold, rate card, floor price, reach and the unsold slots.

    Args:
        month: Optional month as YYYY-MM; default is the current month.
    """
    return service.asset_inventory(month)


@tool()
def brand_ad_history(ctx: CallContext, brand: str) -> dict[str, Any]:
    """A brand's own six-month ad history with us: spend, ROAS, incremental ROAS, CAC and payback per asset, best and worst, unspent co-marketing budget.

    Args:
        brand: Brand name, for example PawPure.
    """
    return service.brand_ad_history(brand)


@tool()
def pick_brands_to_pitch(ctx: CallContext) -> dict[str, Any]:
    """Rank brands worth pitching ad packages to (marketability, headroom, past incremental ROAS, unspent budget, upcoming moment), with reasons, pipeline stage and the marketing contact id."""
    return service.pick_brands_to_pitch()


@tool()
def build_asset_package(ctx: CallContext, brand: str, budget_inr: int = 0, smaller_test: bool = False, placement: str = "") -> dict[str, Any]:
    """Build an ad package for a brand from its best incremental-ROAS assets and real unsold slots within a budget, with expected reach, orders, ROAS, and a ready answer if they say ROI was low. Returns a package id.

    Args:
        brand: Brand name, for example PawPure.
        budget_inr: The budget the brand said it can spend, in rupees; the package is fitted inside it. Leave out (0) only if they named none.
        smaller_test: True to build a small single-asset test instead (use when the brand doubts the ROI).
        placement: Optional. Limit the package to one placement, for example bundle (the combo / bundle slot at checkout) for a cross-category pitch. Leave out for the best mix.
    """
    r = service.build_asset_package(brand, int(budget_inr or 0), bool(smaller_test), placement or "")
    if r.get("ok"):
        r["_title"] = f"build_asset_package {r['brand']} {r['opening_price_text']} ({len(r['items'])} slots)"
    return r


@tool()
def quote_package(ctx: CallContext, package: str, discount_pct: float = 0.0) -> dict[str, Any]:
    """Quote a package at its opening price, or with the discount the brand asks for (a percent off the opening price). Below the lowest price we can offer on our own it is not quoted: it goes to the category manager for approval.

    Args:
        package: Package id from build_asset_package.
        discount_pct: Discount the brand asked for, as a percent off the opening price; 0 for the opening price.
    """
    return service.quote_package(ctx, package, float(discount_pct))


@tool(write=True)
def book_assets(ctx: CallContext, package: str, confirmed: bool = False) -> dict[str, Any]:
    """After the brand's spoken yes, HOLD the package's slots for 48 hours. This is not a booking: the brand gets a deal-summary email right after the call and the booking is final when they confirm it. Read the package and price back and get a clear yes first.

    Args:
        package: Package id from build_asset_package.
        confirmed: True only after the brand's marketing manager said a clear yes to the read-back.
    """
    return service.book_assets(ctx, package, confirmed)


# ---------------- customer campaigns ----------------


@tool()
def find_customer_segments(ctx: CallContext, target: str) -> dict[str, Any]:
    """Find the customer segments that fit a product, brand or subcategory, ranked, with size, best channel and preferred language.

    Args:
        target: A SKU id or name, a brand name, or a subcategory id.
    """
    return service.find_customer_segments(target)


@tool()
def segment_profile(ctx: CallContext, segment: str) -> dict[str, Any]:
    """Profile a customer segment: size, pets, life stage, language, price sensitivity, repurchase cycle, channel reach and past response rates.

    Args:
        segment: Segment id from find_customer_segments.
    """
    return service.segment_profile(segment)


@tool()
def recommend_products_for(ctx: CallContext, segment: str) -> dict[str, Any]:
    """Recommend the SKUs to offer a customer segment, with reasons and the maximum discount the margin rule allows.

    Args:
        segment: Segment id from find_customer_segments.
    """
    return service.recommend_products_for(segment)


@tool()
def draft_campaign(ctx: CallContext, segment: str, product: str, channel: str, offer_pct: float = -1.0, message: str = "") -> dict[str, Any]:
    """Draft a customer campaign: the offer is set by the margin rule and the forecast is attached. Pass the message you wrote (in the segment's preferred language); omit it for a template. Returns a campaign id.

    Args:
        segment: Segment id.
        product: SKU id, for example PAW-T1.
        channel: whatsapp, push, email or in_app.
        offer_pct: Optional discount percent; omit to use the recommended offer. It is capped by the margin rule.
        message: Optional message body you wrote. Only use numbers returned by tools; it is validated.
    """
    return service.draft_campaign(segment, product, channel, float(offer_pct), message)


@tool()
def forecast_campaign(ctx: CallContext, campaign: str) -> dict[str, Any]:
    """Forecast a drafted campaign: audience, reachable customers, expected conversion, orders, revenue and margin, from past response rates.

    Args:
        campaign: Campaign id from draft_campaign.
    """
    return service.forecast_campaign(campaign)


@tool(write=True)
def launch_campaign(ctx: CallContext, campaign: str, confirmed: bool = False) -> dict[str, Any]:
    """Launch a drafted campaign (simulated send). Read the segment, product, channel, offer and size back to the manager and get a clear yes first.

    Args:
        campaign: Campaign id from draft_campaign.
        confirmed: True only after the manager said a clear yes to the read-back.
    """
    return service.launch_campaign(campaign, confirmed)


@tool()
def campaign_results(ctx: CallContext, campaign: str) -> dict[str, Any]:
    """Results of a launched campaign against its forecast (simulated, deterministic).

    Args:
        campaign: Campaign id from draft_campaign.
    """
    return service.campaign_results(campaign)


# ---------------- cross-category growth (maths in growth/crosscat.py, store layer in growth/cross.py) ----------------


@tool()
def cross_category_links(ctx: CallContext, subcategory: str = "", direction: str = "", limit: int = 5) -> dict[str, Any]:
    """Rank the cross-category links from order history: which categories' buyers also buy which others within 14 days, with confidence, lift, typical gap in days, how many have not bought yet and the revenue opportunity. Use it for 'where can treats grow from food buyers?' or 'what do dry food buyers also buy?'.

    Args:
        subcategory: Optional subcategory id or name to look at (for example treats or dry food); empty ranks every link.
        direction: With a subcategory: 'to' for links INTO it (where it can grow from), 'from' for links out of it (what its buyers also buy); empty for either.
        limit: How many links to return; default 5.
    """
    return cross.cross_category_links(subcategory, direction, int(limit or 5))


@tool()
def cross_sell_play(ctx: CallContext, from_subcategory: str, to_subcategory: str, play: str = "") -> dict[str, Any]:
    """Get the plays for one cross-category link (for example dry food buyers -> treats): a checkout bundle slot sold to the brand, a campaign to the buyers who have not tried it, or a joint deal handed to Anchor. Returns the recommended play with Python's numbers and the exact next tool calls.

    Args:
        from_subcategory: The subcategory the customers already buy, for example dry_food.
        to_subcategory: The subcategory to grow, for example treats.
        play: Optional: bundle_slot, campaign or joint_deal; empty for the recommended one.
    """
    return cross.cross_sell_play(from_subcategory, to_subcategory, play)


@tool(write=True)
def propose_cross_sell_play(ctx: CallContext, from_subcategory: str, to_subcategory: str, play: str = "", confirmed: bool = False) -> dict[str, Any]:
    """File a cross-category play for the category manager's approval in the Command center (nothing is created until it is approved; the same play is never filed twice). Read the link and the play back and get a clear yes first.

    Args:
        from_subcategory: The subcategory the customers already buy, for example dry_food.
        to_subcategory: The subcategory to grow, for example treats.
        play: bundle_slot, campaign or joint_deal; empty for the recommended one.
        confirmed: True only after the manager said a clear yes to the read-back.
    """
    if not confirmed:
        return {"ok": False, "error": "Read the link and the play back to the manager and wait for a clear yes, then call again with confirmed=true. Nothing was filed."}
    return cross.propose_play_by_name(from_subcategory, to_subcategory, play)


@tool()
def cross_sell_pitch(ctx: CallContext, brand: str = "") -> dict[str, Any]:
    """For a brand pitch: how this brand's own shoppers (or all platform shoppers, anonymised) buy across categories within 14 days, for example '38% of your dry food shoppers also buy treats within 14 days'. Numbers only, no prices. In a brand pitch call it FIRST, before build_asset_package, and speak one of its numbers before offering the checkout bundle slot.

    Args:
        brand: Brand name, for example PawPure.
    """
    return cross.cross_sell_pitch(brand)

"""Cross-category growth: which categories' buyers also buy which others, and one concrete play for each strong link.

Pure Python over plain dicts (no store, no network, no model): every number a tool or the console shows comes from here.
The affinity is measured from the order history alone (g_customers.purchases); nothing in this module reads the seed rules.

Definitions (A -> B, `window` days, default 14):
- Only customers whose pet type has SKUs in B count (a dog owner is not "missing" litter).
- a_buyers: customers with at least one purchase in A. b_buyers: customers with at least one purchase in B.
- mature A buyers: those with an A purchase at least `window` days old, so the whole window has been observed (a purchase
  from yesterday has not had time to convert and must not count against the link).
- pairs: mature A buyers who bought B on the same day as an A purchase or up to `window` days after it.
- confidence = pairs / mature A buyers ("x% of A buyers also buy B within N days"). support = pairs / all customers.
- lift = confidence / base rate, where the base rate is the share of ALL customers who buy B in an average `window`-day
  stretch of the history. Above 1 means A buyers are more likely to buy B in the window after A than anybody else.
- gap: days from the A purchase to the nearest B purchase after it; the median over the customers in `pairs`.
- not_yet: A buyers who never bought B. recent_not_yet: of those, the ones whose last A purchase is within RECENT_DAYS
  (the audience a campaign can still reach in the buying window).
- addressable_inr = not_yet x average B order value. expected_inr = addressable_inr x confidence (what the observed
  conversion would bring); only expected_inr is used for ranking.
"""

from __future__ import annotations

import statistics
from datetime import date
from typing import Any

from . import calc

WINDOW_DAYS = 14
RECENT_DAYS = 60
MIN_PAIRS = 15  # fewer co-buying customers than this and the link is noise
MIN_LIFT = 1.2
BUNDLE_MIN_CONFIDENCE_PCT = 25.0
BUNDLE_MAX_GAP_DAYS = 14
CAMPAIGN_MIN_AUDIENCE = 25
COMBO_ASSET = "combo_placement"
STRENGTH_ORDER = {"strong": 0, "moderate": 1, "weak": 2}  # ranked links: strong first, then by the rupee opportunity
PLAY_KINDS = ("bundle_slot", "campaign", "joint_deal")


def _ordinal(iso: str) -> int:
    return date.fromisoformat(iso).toordinal()


def label_of(labels: dict[str, str], sub: str) -> str:
    return labels.get(sub) or sub.replace("_", " ").capitalize()


def _lines(customers: list[dict], sku_by_id: dict[str, dict], a_brand: str | None) -> list[tuple[dict, dict, dict]]:
    """Per customer: (customer, {sub: [(ordinal, inr)]} for every purchase, {sub: [...]} for the A side (one brand's SKUs when a_brand is set))."""
    out = []
    for c in customers:
        allsubs: dict[str, list[tuple[int, int]]] = {}
        asubs: dict[str, list[tuple[int, int]]] = {}
        for p in c.get("purchases") or []:
            s = sku_by_id.get(p["sku"])
            if not s:
                continue
            row = (_ordinal(p["date"]), int(p["inr"]))
            allsubs.setdefault(s["subcategory"], []).append(row)
            if a_brand is None or s["brand_id"] == a_brand:
                asubs.setdefault(s["subcategory"], []).append(row)
        out.append((c, allsubs, asubs))
    return out


def _gap(a_rows: list[tuple[int, int]], b_rows: list[tuple[int, int]], window: int) -> int | None:
    best = None
    for a, _ in a_rows:
        for b, _ in b_rows:
            d = b - a
            if 0 <= d <= window and (best is None or d < best):
                best = d
    return best


def _base_rate(per: list[tuple[dict, dict, dict]], sub: str, lo: int, hi: int, window: int, pets: set[str]) -> float:
    """Average share of customers (of a pet type that has SKUs in `sub`) with a purchase in `sub` inside a window-day stretch
    that starts on a day in [lo, hi]."""
    per = [x for x in per if x[0]["pet_type"] in pets]
    if hi < lo or not per:
        return 0.0
    covered = [0] * (hi - lo + 1)
    for _, allsubs, _a in per:
        days: set[int] = set()
        for o, _ in allsubs.get(sub, ()):
            days.update(range(max(lo, o - window), min(hi, o) + 1))
        for r in days:
            covered[r - lo] += 1
    return sum(covered) / (len(covered) * len(per))


def strength(confidence_pct: float, lift: float) -> str:
    if confidence_pct >= 25 and lift >= 2:
        return "strong"
    if confidence_pct >= 12 and lift >= 1.5:
        return "moderate"
    return "weak"


def affinity(customers: list[dict], skus: list[dict], as_of: date, window: int = WINDOW_DAYS,
             a_brand: str | None = None) -> dict[str, Any]:  # fmt: skip
    """Affinity for every ordered pair of subcategories. a_brand restricts the A side to one brand's SKUs (that brand's own shoppers)."""
    sku_by_id = {s["id"]: s for s in skus}
    subs = sorted({s["subcategory"] for s in skus})
    per = _lines(customers, sku_by_id, a_brand)
    n = len(customers)
    today_o = as_of.toordinal()
    first_o = min((o for _, allsubs, _a in per for rows in allsubs.values() for o, _ in rows), default=today_o)
    # per subcategory: buyers, orders (one per customer and day) and the average order value
    stats: dict[str, dict[str, Any]] = {}
    for sub in subs:
        buyers = orders = inr_total = 0
        for _, allsubs, _a in per:
            rows = allsubs.get(sub)
            if not rows:
                continue
            buyers += 1
            orders += len({o for o, _ in rows})
            inr_total += sum(v for _, v in rows)
        stats[sub] = {"id": sub, "buyers": buyers, "share_pct": round(100 * buyers / n, 1) if n else 0.0, "orders": orders,
                      "avg_order_inr": int(round(inr_total / orders)) if orders else 0}  # fmt: skip
    pets_for = {b: {s["pet_type"] for s in skus if s["subcategory"] == b} for b in subs}  # who can buy B at all (litter: cats only)
    base = {b: _base_rate(per, b, first_o, today_o - window, window, pets_for[b]) for b in subs}
    links = []
    for a in subs:
        for b in subs:
            if a == b:
                continue
            n_a = n_mature = conv = never = recent = ready = 0
            gaps: list[int] = []
            pets = {"dog": 0, "cat": 0}
            for c, allsubs, asubs in per:
                a_rows, b_rows = asubs.get(a), allsubs.get(b)
                if not a_rows or c["pet_type"] not in pets_for[b]:
                    continue
                n_a += 1
                mature = [r for r in a_rows if r[0] <= today_o - window]
                if mature:
                    n_mature += 1
                    g = _gap(mature, b_rows, window) if b_rows else None
                    if g is not None:
                        conv += 1
                        gaps.append(g)
                if not b_rows:
                    never += 1
                    last_a = max(o for o, _ in a_rows)
                    if today_o - last_a <= RECENT_DAYS:
                        recent += 1
                        pets[c["pet_type"]] = pets.get(c["pet_type"], 0) + 1
                    if today_o - last_a <= window:
                        ready += 1
            n_b = stats[b]["buyers"]
            conf = 100 * conv / n_mature if n_mature else 0.0
            lift = (conf / 100) / base[b] if base[b] else 0.0
            avg_b = stats[b]["avg_order_inr"]
            links.append({
                "id": f"{a}>{b}", "from": a, "to": b, "window_days": window, "a_buyers": n_a, "a_mature": n_mature, "b_buyers": n_b, "pairs": conv,
                "base_rate_pct": round(100 * base[b], 1),
                "support_pct": round(100 * conv / n, 1) if n else 0.0, "confidence_pct": round(conf, 1), "lift": round(lift, 2),
                "median_gap_days": int(statistics.median(gaps)) if gaps else None, "not_yet": never, "recent_not_yet": recent,
                "ready_now": ready, "pets_recent_not_yet": pets, "avg_b_order_inr": avg_b, "addressable_inr": never * avg_b,
                "expected_inr": int(round(never * (conf / 100) * avg_b)), "strength": strength(conf, lift),
                "ranked": conv >= MIN_PAIRS and lift >= MIN_LIFT,
            })  # fmt: skip
    links.sort(key=lambda link: (not link["ranked"], STRENGTH_ORDER[link["strength"]], -link["expected_inr"]))
    return {"window_days": window, "customers": n, "as_of": as_of.isoformat(), "a_brand": a_brand,
            "subcategories": [stats[s] for s in subs], "links": links}  # fmt: skip


def find_link(aff: dict[str, Any], a: str, b: str) -> dict | None:
    return next((link for link in aff["links"] if link["from"] == a and link["to"] == b), None)


def top_links(aff: dict[str, Any], subcategory: str = "", direction: str = "", limit: int = 5) -> list[dict]:
    """Ranked links. direction 'to': links INTO the subcategory (where can it grow from); 'from': links out of it; '' either."""
    out = [link for link in aff["links"] if link["ranked"]]
    if subcategory:
        if direction == "to":
            out = [link for link in out if link["to"] == subcategory]
        elif direction == "from":
            out = [link for link in out if link["from"] == subcategory]
        else:
            out = [link for link in out if subcategory in (link["from"], link["to"])]
    return out[: max(1, int(limit))]


def link_sentence(link: dict, labels: dict[str, str], own_shoppers: bool = False) -> str:
    """One spoken-friendly sentence with the headline numbers (all from the link)."""
    a, b = label_of(labels, link["from"]).lower(), label_of(labels, link["to"]).lower()
    who = f"your {a} shoppers" if own_shoppers else f"{a} buyers"
    gap = f", typically {link['median_gap_days']} days later" if link["median_gap_days"] else ""
    return (f"{link['confidence_pct']:g}% of {who} also buy {b} within {link['window_days']} days{gap} "
            f"({link['lift']:g}x the usual rate).")


def public_link(link: dict, labels: dict[str, str]) -> dict[str, Any]:
    """A link as a tool or the console shows it: raw numbers plus the pre-formatted text the model should quote."""
    return {**link, "from_label": label_of(labels, link["from"]), "to_label": label_of(labels, link["to"]),
            "headline": link_sentence(link, labels), "addressable_text": calc.inr(link["addressable_inr"]),
            "expected_text": calc.inr(link["expected_inr"]), "avg_b_order_text": calc.inr_full(link["avg_b_order_inr"])}  # fmt: skip


def matrix(aff: dict[str, Any], labels: dict[str, str]) -> dict[str, Any]:
    """Compact network/matrix data for the console: nodes (category, share of customers) and every ranked link."""
    nodes = [{"id": s["id"], "label": label_of(labels, s["id"]), "buyers": s["buyers"], "share_pct": s["share_pct"]} for s in aff["subcategories"]]
    cells = {link["id"]: {"confidence_pct": link["confidence_pct"], "lift": link["lift"], "ranked": link["ranked"],
                          "strength": link["strength"], "expected_inr": link["expected_inr"]} for link in aff["links"]}  # fmt: skip
    return {"nodes": nodes, "cells": cells}


# ---------------- audiences ----------------


def audience(customers: list[dict], skus: list[dict], a: str, b: str, as_of: date, a_brand: str | None = None,
             pet: str | None = None) -> list[dict]:  # fmt: skip
    """A buyers (last A purchase within RECENT_DAYS) who never bought B; optionally one pet type."""
    sku_by_id = {s["id"]: s for s in skus}
    today_o = as_of.toordinal()
    out = []
    for c, allsubs, asubs in _lines(customers, sku_by_id, a_brand):
        a_rows = asubs.get(a)
        if not a_rows or allsubs.get(b) or (pet and c["pet_type"] != pet):
            continue
        if today_o - max(o for o, _ in a_rows) <= RECENT_DAYS:
            out.append(c)
    return out


def cross_segment_id(a: str, b: str, pet: str) -> str:
    return f"xsell_{a}_to_{b}_{pet}"


def cross_segment(d: calc.Data, customers: list[dict], a: str, b: str, pet: str, labels: dict[str, str]) -> dict[str, Any]:
    """The audience as a normal customer segment row (same shape as g_segments), so draft_campaign and the console work unchanged."""
    members = audience(customers, d.skus, a, b, d.today, pet=pet)
    la, lb = label_of(labels, a).lower(), label_of(labels, b).lower()
    return calc.segment_row(
        cross_segment_id(a, b, pet), f"{pet.capitalize()} parents: bought {la}, no {lb} yet",
        f"{pet} owners who bought {la} in the last {RECENT_DAYS} days and never bought {lb}",
        {"pet_type": pet, "subcategories": [b], "needs_grain_free": False}, members, {s["id"]: s for s in d.skus})  # fmt: skip


# ---------------- plays ----------------


def _brand_ranking(d: calc.Data, sub: str, pet: str | None) -> list[dict[str, Any]]:
    """Brands with in-stock SKUs in `sub` (for this pet), best first by the sales-weighted marketability of those SKUs."""
    scored = calc.marketability_all(d)
    by_brand: dict[str, list[dict]] = {}
    for s in d.skus:
        if s["subcategory"] == sub and (not pet or s["pet_type"] == pet) and s["stock_cover_days"] >= calc.BLOCK_COVER_DAYS:
            by_brand.setdefault(s["brand_id"], []).append(s)
    rows = []
    for bid, ss in by_brand.items():
        w = [max(1, sum(s["weekly_sales"][-4:])) for s in ss]
        score = sum(scored[s["id"]]["score"] * x for s, x in zip(ss, w, strict=True)) / sum(w)
        best = max(ss, key=lambda s: scored[s["id"]]["score"])
        rows.append({"brand_id": bid, "brand": d.brand_by_id[bid]["name"], "score": round(score, 1), "best_sku": best})
    rows.sort(key=lambda r: -r["score"])
    return rows


def combo_slots(d: calc.Data) -> list[dict]:
    today = d.today.isoformat()
    return sorted((s for s in calc.unsold_slots(d, COMBO_ASSET) if s["start_date"] >= today), key=lambda s: s["start_date"])


def plan_plays(d: calc.Data, customers: list[dict], link: dict, labels: dict[str, str]) -> dict[str, Any]:
    """All plays that fit a link, with the recommended one and why. Python decides; the model explains.

    bundle_slot: sell a checkout bundle (combo placement) to the B brand. campaign: message the A buyers who have not bought B.
    joint_deal: ask the B brand to co-fund a bundle (hand-off to Anchor). Prices are not here: build_asset_package prices the slot.
    """
    a, b = link["from"], link["to"]
    la, lb = label_of(labels, a), label_of(labels, b)
    pets = link["pets_recent_not_yet"]
    pet = max(pets, key=lambda k: pets[k]) if any(pets.values()) else None
    ranking = _brand_ranking(d, b, pet)
    top = ranking[0] if ranking else None
    brand = d.brand_by_id[top["brand_id"]] if top else None
    plays: list[dict[str, Any]] = []

    # ---- bundle slot sold to the B brand
    slots = combo_slots(d)
    blocked = None
    if not brand:
        blocked = f"no {lb.lower()} brand has a SKU in stock"
    elif not brand.get("mkt_counterparty_id"):
        blocked = f"no marketing contact on file for {brand['name']}"
    elif not slots:
        blocked = "no unsold combo / bundle placements left this month"
    held = slots[:2]
    reach = sum(s["reach"] for s in held)
    pitch = (f"{link['confidence_pct']:g}% of {la.lower()} buyers also buy {lb.lower()} within {link['window_days']} days; "
             f"{link['not_yet']:,} have not bought {lb.lower()} yet") if brand else ""
    plays.append({
        "kind": "bundle_slot", "title": f"Sell a {la} + {lb} checkout bundle slot to {brand['name'] if brand else 'a ' + lb.lower() + ' brand'}",
        "eligible": blocked is None, "blocked": blocked, "brand": brand["name"] if brand else None, "brand_id": brand["id"] if brand else None,
        "contact_id": (brand or {}).get("mkt_counterparty_id"), "slots_available": len(slots), "slots_in_play": len(held), "reach": reach,
        "pitch": pitch, "audience": link["not_yet"],
        "expected": {"b_orders": int(round(link["recent_not_yet"] * link["confidence_pct"] / 100)), "b_revenue_inr": int(round(link["recent_not_yet"] * link["confidence_pct"] / 100 * link["avg_b_order_inr"])),
                     "basis": f"{link['recent_not_yet']:,} recent {la.lower()} buyers without {lb.lower()} x {link['confidence_pct']:g}% observed conversion x average {lb.lower()} order, in the customer sample analysed; "
                              "the slot's price and ROI come from build_asset_package"},
        "steps": [f"Call {brand['name']}'s marketing contact (or open the pitch call)" if brand else "Find a brand",
                  "Lead with the confidence and gap numbers, ask their budget",
                  "build_asset_package with placement 'bundle', quote_package, book_assets after a spoken yes"],
        "tools": ["build_asset_package", "quote_package", "book_assets"],
    })  # fmt: skip

    # ---- campaign to A buyers who have not bought B
    seg = sku = None
    cblocked = None
    forecast = offer = channel = None
    members = []
    if not pet:
        cblocked = "nobody is waiting: every recent A buyer has already bought B"
    else:
        members = audience(customers, d.skus, a, b, d.today, pet=pet)
        if len(members) < CAMPAIGN_MIN_AUDIENCE:
            cblocked = f"only {len(members)} reachable customers (needs {CAMPAIGN_MIN_AUDIENCE})"
        else:
            seg = cross_segment(d, customers, a, b, pet, labels)
            ranked_skus = _brand_ranking(d, b, pet)
            sku = ranked_skus[0]["best_sku"] if ranked_skus else None
            if sku is None:
                cblocked = f"no {lb.lower()} SKU for {pet}s has enough stock"
    if seg is not None and sku is not None:
        bc = calc.best_channel(d, seg)
        channel = bc.get("channel") or "whatsapp"
        offer = calc.draft_offer(sku, seg, d.margin_floor_pct, None)
        forecast = calc.forecast_campaign(d, seg, sku, channel, offer)
    plays.append({
        "kind": "campaign", "title": f"Message {pet or ''} {la.lower()} buyers who have not tried {lb.lower()}".replace("  ", " "),
        "eligible": cblocked is None, "blocked": cblocked, "segment_id": seg["id"] if seg else None, "segment_name": seg["name"] if seg else None,
        "audience": len(members), "product": {"id": sku["id"], "name": sku["name"]} if sku else None, "channel": channel,
        "offer_pct": offer["pct"] if offer else None,
        "expected": {k: forecast[k] for k in ("reachable", "expected_conversion_pct", "expected_orders", "expected_revenue_inr")} if forecast else None,
        "steps": ["Create the audience segment", "draft_campaign with the product and channel (offer set by the margin rule)",
                  "forecast_campaign, read it back, launch_campaign after a spoken yes"],
        "tools": ["draft_campaign", "forecast_campaign", "launch_campaign"],
    })  # fmt: skip

    # ---- joint deal, handed to Anchor
    jblocked = None
    if not brand:
        jblocked = f"no {lb.lower()} brand to negotiate with"
    elif not brand.get("counterparty_id"):
        jblocked = f"no vendor contact on file for {brand['name']}"
    goal = ""
    if brand and not jblocked:
        goal = (f"Propose a joint {la.lower()} + {lb.lower()} bundle to {brand['name']}: {link['confidence_pct']:g}% of {la.lower()} buyers also buy "
                f"{lb.lower()} within {link['window_days']} days and {link['not_yet']:,} have not bought it yet. Ask them to co-fund the bundle "
                "discount and agree launch support. Do not quote any number other than these.")  # fmt: skip
    plays.append({
        "kind": "joint_deal", "title": f"Ask {brand['name'] if brand else 'the ' + lb.lower() + ' brand'} to co-fund a {la} + {lb} bundle (Anchor)",
        "eligible": jblocked is None, "blocked": jblocked, "brand": brand["name"] if brand else None, "agent": "anchor",
        "counterparty_id": (brand or {}).get("counterparty_id"), "goal": goal, "audience": link["not_yet"],
        "steps": ["create_task for Anchor with the goal below, after a read-back", "Anchor negotiates promo funding within the playbook"],
        "tools": ["create_task"],
    })  # fmt: skip

    by_kind = {p["kind"]: p for p in plays}
    rec, why = None, ""
    if by_kind["bundle_slot"]["eligible"] and link["confidence_pct"] >= BUNDLE_MIN_CONFIDENCE_PCT and (link["median_gap_days"] or 99) <= BUNDLE_MAX_GAP_DAYS:
        rec = "bundle_slot"
        why = (f"{link['confidence_pct']:g}% convert within {link['window_days']} days (median {link['median_gap_days']}), so a checkout bundle "
               f"lands inside the buying window and sells inventory we own")  # fmt: skip
    elif by_kind["campaign"]["eligible"]:
        rec = "campaign"
        why = f"{by_kind['campaign']['audience']:,} {pet} buyers are in the window and have not bought {lb.lower()}; we can reach them ourselves"
    elif by_kind["joint_deal"]["eligible"]:
        rec = "joint_deal"
        why = "no audience or slot we can use directly; a co-funded bundle with the brand is the remaining route"
    elif by_kind["bundle_slot"]["eligible"]:
        rec = "bundle_slot"
        why = "the only play with inventory and a contact"
    for p in plays:
        p["recommended"] = p["kind"] == rec
    return {"link": public_link(link, labels), "recommended": rec, "why": why, "plays": plays}


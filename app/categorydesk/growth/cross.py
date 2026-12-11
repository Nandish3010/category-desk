"""Store-facing layer for cross-category growth plays (Compass tools and the console's Cross-category panel).

Loads the order history, calls the pure maths in crosscat.py and, for the console button, proposes a play as an approval
(kind `cross_sell_play`): nothing is created until the category manager approves it, and the approval can be undone. Prices
stay with build_asset_package / quote_package; this module never shows a rate card, a floor or a walk-away price.
"""

from __future__ import annotations

from typing import Any

from .. import db, rules
from ..packs import get_pack
from ..store import Txn, get_store
from ..tools.common import create_approval, register_applier
from . import calc, crosscat, service
from .calc import Data

DEFINITIONS = ("confidence = share of the A buyers whose purchase is at least the window old who bought B within the window; lift = confidence "
               "divided by the share of all customers who buy B in an average window; gap = days from the A purchase to the B purchase; "
               "not_yet = A buyers who never bought B; expected = not_yet x confidence x average B order value.")


def labels() -> dict[str, str]:
    return dict(get_pack().subcategories)


def _load(window: int = crosscat.WINDOW_DAYS) -> tuple[Data, list[dict], dict[str, Any]]:
    d = service.load()
    customers = get_store().find("g_customers", order_by="id")
    return d, customers, crosscat.affinity(customers, d.skus, d.today, window)


def resolve_sub(text: str, aff: dict[str, Any], lab: dict[str, str]) -> str | None:
    t = calc._norm(text)
    if not t:
        return None
    ids = [s["id"] for s in aff["subcategories"]]
    for sid in ids:
        if t in (calc._norm(sid), calc._norm(crosscat.label_of(lab, sid))):
            return sid
    hits = [sid for sid in ids if t in calc._norm(sid) or t in calc._norm(crosscat.label_of(lab, sid)) or calc._norm(crosscat.label_of(lab, sid)) in t]
    return hits[0] if len(hits) == 1 else None


def _unknown(text: str, aff: dict[str, Any], lab: dict[str, str]) -> dict[str, Any]:
    known = ", ".join(f"{s['id']} ({crosscat.label_of(lab, s['id'])})" for s in aff["subcategories"])
    return {"ok": False, "error": f"Unknown subcategory '{text}'. Known: {known}"}


def _brief_play(p: dict[str, Any]) -> dict[str, Any]:
    keep = ("kind", "recommended", "eligible", "blocked", "title", "brand", "contact_id", "audience", "slots_available", "segment_id",
            "segment_name", "product", "channel", "offer_pct", "expected", "agent", "counterparty_id", "goal", "steps")  # fmt: skip
    return {k: p[k] for k in keep if k in p}


# ---------------- tools ----------------


def cross_category_links(subcategory: str = "", direction: str = "", limit: int = 5) -> dict[str, Any]:
    """Top cross-category links, ranked, optionally into or out of one subcategory."""
    d, customers, aff = _load()
    lab = labels()
    sub = ""
    if (subcategory or "").strip():
        sub = resolve_sub(subcategory, aff, lab) or ""
        if not sub:
            return _unknown(subcategory, aff, lab)
    direction = (direction or "").strip().lower()
    if direction not in ("", "to", "from"):
        return {"ok": False, "error": "direction must be 'to' (links into the subcategory), 'from' (links out of it) or empty"}
    rows = crosscat.top_links(aff, sub, direction, limit)
    out = []
    for link in rows:
        plan = crosscat.plan_plays(d, customers, link, lab) if len(out) < 3 else None
        item = crosscat.public_link(link, lab)
        if plan:
            item["recommended_play"] = {"kind": plan["recommended"], "why": plan["why"]}
        out.append(item)
    res: dict[str, Any] = {"ok": True, "window_days": aff["window_days"], "customers_analysed": aff["customers"], "links": out, "definitions": DEFINITIONS}
    if sub:
        res["subcategory"] = {"id": sub, "label": crosscat.label_of(lab, sub), "direction": direction or "either"}
    if not out:
        res["note"] = "No link in that direction is strong enough to rank (needs enough co-buying customers and a lift above 1.2)."
    else:
        res["next"] = "For the play behind a link call cross_sell_play(from_subcategory, to_subcategory)."
    res["_title"] = f"cross_category_links {sub or 'all'} {direction}".strip()
    return res


def cross_sell_play(from_subcategory: str, to_subcategory: str, play: str = "") -> dict[str, Any]:
    """The plays for one link (recommended first) with numbers and the exact next tool calls. Saves the audience segment so draft_campaign can use it."""
    d, customers, aff = _load()
    lab = labels()
    a, b = resolve_sub(from_subcategory, aff, lab), resolve_sub(to_subcategory, aff, lab)
    if not a:
        return _unknown(from_subcategory, aff, lab)
    if not b:
        return _unknown(to_subcategory, aff, lab)
    if a == b:
        return {"ok": False, "error": "A cross-category link needs two different subcategories."}
    link = crosscat.find_link(aff, a, b)
    if link is None:
        return {"ok": False, "error": "No order history for that pair."}
    plan = crosscat.plan_plays(d, customers, link, lab)
    want = (play or "").strip().lower().replace(" ", "_")
    if want and want not in crosscat.PLAY_KINDS:
        return {"ok": False, "error": f"play must be one of {', '.join(crosscat.PLAY_KINDS)} (or empty for the recommended one)"}
    chosen = want or plan["recommended"]
    res: dict[str, Any] = {"ok": True, "link": plan["link"], "link_is_ranked": link["ranked"], "recommended": plan["recommended"], "why": plan["why"],
                           "plays": [_brief_play(p) for p in plan["plays"]]}  # fmt: skip
    if not link["ranked"]:
        res["warning"] = "This link is too weak to build a play on (few customers buy both, or no lift over the normal rate). Say so."
    sel = next((p for p in plan["plays"] if p["kind"] == chosen), None)
    if sel and sel["eligible"]:
        next_steps = []
        if sel["kind"] == "bundle_slot":
            budget = _bundle_budget(d, sel)
            next_steps.append({"tool": "build_asset_package", "args": {"brand": sel["brand"], "placement": "bundle", "budget_inr": budget},
                               "note": "drafts the bundle package; the brand's own marketing contact is on a separate pitch call (counterparty "
                                       f"{sel['contact_id']}); price it with quote_package, book_assets only after their spoken yes"})  # fmt: skip
        elif sel["kind"] == "campaign":
            pet = str(sel["segment_id"]).rsplit("_", 1)[1]
            get_store().put("g_segments", crosscat.cross_segment(d, customers, a, b, pet, lab))  # the audience is a normal segment from now on (same id every time)
            next_steps.append({"tool": "draft_campaign", "args": {"segment": sel["segment_id"], "product": (sel["product"] or {}).get("id"), "channel": sel["channel"]},
                               "note": "you write the message in the segment's preferred language; then forecast_campaign, read back, launch_campaign after a yes"})  # fmt: skip
        else:
            next_steps.append({"tool": "create_task", "args": {"agent": "anchor", "counterparty_id": sel["counterparty_id"], "goal": sel["goal"]},
                               "note": "read the task back to the manager and get a clear yes before confirmed=true"})  # fmt: skip
        res["selected"] = sel["kind"]
        res["next_steps"] = next_steps
    elif sel:
        res["selected"] = sel["kind"]
        res["selected_blocked"] = sel["blocked"]
    res["_title"] = f"cross_sell_play {a} → {b}: {res.get('selected') or 'none'}"
    return res


def _bundle_budget(d: Data, play: dict[str, Any]) -> int:
    """The package budget for the bundle play: the opening price of the slots in play, rounded up to a thousand."""
    brand = d.brand_by_id[play["brand_id"]]
    pr = calc.classify_brand(d, brand)
    slots = crosscat.combo_slots(d)[: play["slots_in_play"]]
    total = sum(s["rate_inr"] for s in slots) * pr["open_pct"] / 100
    return int(-(-total // 1000) * 1000)


def cross_sell_pitch(brand: str) -> dict[str, Any]:
    """What a brand's marketing contact may hear: how its own shoppers (or the platform's) move between its categories. Numbers only, no prices."""
    d, customers, aff_all = _load()
    lab = labels()
    b, err = service._brand_or_err(d, brand)
    if err:
        return err
    mine = {s["subcategory"] for s in d.skus if s["brand_id"] == b["id"]}
    aff_own = crosscat.affinity(customers, d.skus, d.today, a_brand=b["id"])
    pitches: list[dict[str, Any]] = []
    for target in sorted(mine):
        best = None
        for aff, basis in ((aff_own, "own"), (aff_all, "platform")):
            for link in aff["links"]:
                if link["to"] != target or link["from"] == target or not link["ranked"]:
                    continue
                if basis == "own" and link["from"] not in mine:
                    continue
                if basis == "platform" and link["from"] in mine and any(x["to"] == target and x["from"] == link["from"] for x in aff_own["links"] if x["ranked"]):
                    continue
                cand = (link["confidence_pct"] * (1.15 if basis == "own" else 1.0), basis, link)
                if best is None or cand[0] > best[0]:
                    best = cand
        if best:
            _, basis, link = best
            exp_orders = int(round(link["recent_not_yet"] * link["confidence_pct"] / 100))
            pitches.append({
                "your_category": crosscat.label_of(lab, target), "basis": "your own shoppers" if basis == "own" else "all shoppers on the platform",
                "headline": crosscat.link_sentence(link, lab, own_shoppers=basis == "own"), "confidence_pct": link["confidence_pct"],
                "lift": link["lift"], "typical_days_to_buy": link["median_gap_days"], "window_days": link["window_days"],
                "shoppers_who_have_not_bought_yet": link["not_yet"], "recent_shoppers_who_have_not_bought_yet": link["recent_not_yet"],
                "expected_extra_orders_in_window": exp_orders, "avg_order_value_text": calc.inr_full(link["avg_b_order_inr"]),
                "from": link["from"], "to": link["to"],
            })  # fmt: skip
    pitches.sort(key=lambda p: -p["confidence_pct"])
    slots = crosscat.combo_slots(d)
    if not pitches:
        return {"ok": True, "brand": b["name"], "pitches": [], "note": "No cross-category link is strong enough to pitch for this brand's categories. Say so; do not invent one."}
    return {"ok": True, "brand": b["name"], "pitches": pitches[:3], "bundle_slots_available": len(slots),
            "next": "If they are interested: build_asset_package(brand, budget_inr, placement='bundle') for the checkout bundle slot. Quote only the numbers above; "
                    "say nothing about other brands.",
            "_title": f"cross_sell_pitch {b['name']} ({len(pitches)} links)"}  # fmt: skip


# ---------------- console: panel data, play detail, propose ----------------


def panel() -> dict[str, Any]:
    d, customers, aff = _load()
    lab = labels()
    ranked = [crosscat.public_link(link, lab) for link in aff["links"] if link["ranked"]]
    return {"loaded": True, "window_days": aff["window_days"], "customers": aff["customers"], "as_of": aff["as_of"],
            "subcategories": [{**s, "label": crosscat.label_of(lab, s["id"])} for s in aff["subcategories"]],
            "matrix": crosscat.matrix(aff, lab), "links": ranked, "definitions": DEFINITIONS}  # fmt: skip


def link_detail(a: str, b: str) -> dict[str, Any] | None:
    d, customers, aff = _load()
    lab = labels()
    link = crosscat.find_link(aff, a, b)
    if link is None:
        return None
    plan = crosscat.plan_plays(d, customers, link, lab)
    return {"ok": True, "link": plan["link"], "ranked": link["ranked"], "recommended": plan["recommended"], "why": plan["why"],
            "plays": [{k: v for k, v in p.items()} for p in plan["plays"]]}  # fmt: skip


def _row(table: str, row: dict) -> dict[str, Any]:
    return {"table": table, "row": row}


def propose_play(a: str, b: str, kind: str = "") -> dict[str, Any]:
    """The console's 'create' button: prepare the rows for a play and file them as an approval. Nothing is created until the manager approves."""
    d, customers, aff = _load()
    lab = labels()
    link = crosscat.find_link(aff, a, b)
    if link is None:
        return {"ok": False, "error": "No such link."}
    plan = crosscat.plan_plays(d, customers, link, lab)
    kind = kind or plan["recommended"] or ""
    play = next((p for p in plan["plays"] if p["kind"] == kind), None)
    if not play:
        return {"ok": False, "error": f"play must be one of {', '.join(crosscat.PLAY_KINDS)}"}
    if not play["eligible"]:
        return {"ok": False, "error": f"That play is not possible right now: {play['blocked']}."}
    la, lb = crosscat.label_of(lab, a), crosscat.label_of(lab, b)
    rows: list[dict] = []
    if kind == "bundle_slot":
        brand = d.brand_by_id[play["brand_id"]]
        budget = _bundle_budget(d, play)
        _pkg, prows = service._package_rows(d, brand, budget, False, (crosscat.COMBO_ASSET,))
        if not prows:
            return {"ok": False, "error": "Nothing unsold fits a bundle package for that brand."}
        rows = [_row("g_packages", r) for r in prows]
        what = f"draft a checkout bundle package for {brand['name']} ({la} + {lb}); booking still needs the brand's spoken yes and email confirmation"
    elif kind == "campaign":
        pet = next((k for k, v in sorted(link["pets_recent_not_yet"].items(), key=lambda kv: -kv[1]) if v), None)
        seg = crosscat.cross_segment(d, customers, a, b, pet or "dog", lab)
        sku = d.sku_by_id[play["product"]["id"]]
        prep = service._prepare_campaign(d, seg, sku, play["channel"] or "whatsapp")
        if not prep["ok"]:
            return {"ok": False, "error": prep["error"]}
        rows = [_row("g_segments", seg), _row("g_campaigns", prep["row"])]
        what = f"save the audience ({seg['size']} customers) and draft a {prep['channel']} campaign for {sku['name']}; launching still needs a spoken yes"
    else:
        tid = db.new_id("TSK")
        rows = [_row("tasks", {"id": tid, "agent": "anchor", "counterparty_id": play["counterparty_id"], "goal": play["goal"], "status": "open",
                               "created_by": "compass", "ts": db.now()})]  # fmt: skip
        what = f"hand Anchor a task to ask {play['brand']} to co-fund a {la} + {lb} bundle"
    key = f"{a}>{b}:{kind}"
    st = get_store()
    for ap in st.find("approvals", {"status": "pending"}):
        pl = db.jloads(ap["payload"], {}) or {}
        if ap["kind"] == "cross_sell_play" and (pl.get("args") or {}).get("key") == key:
            return {"ok": True, "approval_id": ap["id"], "already_pending": True, "summary": pl.get("summary", "")}
    summary = f"Cross-category play {la} → {lb} ({kind.replace('_', ' ')}): {what}"
    check = rules._res(False, "growth.cross_sell_play", None, kind, f"A cross-category play needs the category manager's OK before it is created ({kind.replace('_', ' ')}).")
    row = create_approval(None, "cross_sell_play", "compass", {"args": {"key": key, "kind": kind, "from": a, "to": b, "rows": rows}, "brand": play.get("brand")},
                          check, summary)  # fmt: skip
    return {"ok": True, "approval_id": row["id"], "summary": summary}


def propose_play_by_name(from_subcategory: str, to_subcategory: str, play: str = "") -> dict[str, Any]:
    """Voice path of propose_play: resolve the subcategory names, then file the approval (deduped by link and play)."""
    _d, _c, aff = _load()
    lab = labels()
    a, b = resolve_sub(from_subcategory, aff, lab), resolve_sub(to_subcategory, aff, lab)
    if not a:
        return _unknown(from_subcategory, aff, lab)
    if not b:
        return _unknown(to_subcategory, aff, lab)
    want = (play or "").strip().lower().replace(" ", "_")
    return propose_play(a, b, want)


_GUARDED = {"g_campaigns": ("launched",), "g_packages": ("booked", "verbal_yes", "quoted", "pending_approval")}


def _apply_cross_sell_play(t: Txn, args: dict) -> tuple[dict, str]:
    specs = args["rows"]
    before = [(s["table"], s["row"]["id"], t.snapshot(s["table"], s["row"]["id"])) for s in specs]  # all reads first
    restore, delete, made = [], [], []
    for (table, rid, snap), spec in zip(before, specs, strict=True):
        if snap and snap["values"].get("status") in _GUARDED.get(table, ()):
            continue  # already launched or in a deal: never overwrite
        t.put(table, spec["row"])
        made.append(f"{table}:{rid}")
        if snap:
            restore.append(snap)
        else:
            delete.append({"table": table, "key": {"id": rid}})
    return {"restore": restore, "delete": delete}, f"Created cross-category play {args['from']} → {args['to']} ({args['kind'].replace('_', ' ')}): {', '.join(made) or 'nothing new'}"


register_applier("cross_sell_play")(_apply_cross_sell_play)


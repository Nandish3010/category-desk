"""Scripted Compass for MODE=mock (no key): same interface as the Script classes in mock_live.py.

Manager call: growth plan for treats -> brand to pitch -> customer campaign to the matched segment -> task to Anchor.
Brand call (kind brand_marketing): pitch -> package -> ROI objection -> quote (floor/approval) -> booking.
Tools run for real through common.run_tool, so state, events and approvals update live.
"""

from __future__ import annotations

import re
from typing import Any

from .. import memory
from ..session import CallContext
from ..tools import common
from . import calc

YES = ("yes", "yeah", "sure", "go ahead", "ok", "okay", "do it", "confirm", "please do", "haan", "kar do", "done")
END = ("bye", "goodbye", "thank you", "thanks", "that's all", "that is all", "dhanyavaad")


def _has(t: str, words: tuple[str, ...] | list[str]) -> bool:
    low = f" {t.lower()} "
    return any(w in low for w in words)


def _yes(t: str) -> bool:
    return _has(t, YES)


def _amount(text: str) -> int | None:
    m = re.search(r"(\d+(?:\.\d+)?)\s*(lakh|lac|lakhs|l\b)", text.lower())
    if m:
        return int(round(float(m.group(1)) * 100_000))
    m = re.search(r"(?:rs\.?|₹|inr)?\s*(\d[\d,]{4,})", text.lower())
    return int(m.group(1).replace(",", "")) if m else None


class GrowthCompassScript:
    def __init__(self, ctx: CallContext):
        self.ctx = ctx
        self.stage = 0
        self.data: dict[str, Any] = {}

    def tool(self, name: str, **args: Any) -> dict[str, Any]:
        return common.run_tool(self.ctx, name, args)

    def memory_hook(self) -> str:
        mem = memory.load(self.ctx.counterparty["id"])
        for c in mem["open_commitments"]:
            return f"Last time we agreed: {c['text']}. "
        return ""

    async def start(self) -> list[tuple[str, Any]]:
        if self.ctx.counterparty.get("kind") == "brand_marketing":
            return await self._pitch_start()
        m = self.tool("get_category_metrics", subcategory="treats")
        g = self.tool("find_assortment_gaps")
        a = self.tool("list_brand_applications", status="new")
        sub = (m.get("subcategories") or [{}])[0]
        gap = (g.get("gaps") or [{}])[0]
        brands = ", ".join(x["brand"] for x in a.get("applications", []))
        return [("say", f"Hello, Compass here. Treats are at {sub.get('latest_growth_pct')}% this week. The gap is in "
                        f"{gap.get('subcategory', '').replace('_', ' ')}: our share is {gap.get('our_share_pct')}% against "
                        f"{gap.get('market_share_pct')}% for the market. New brand applications: {brands}. "
                        "What would you like to do, and what budget do we have this month?")]  # fmt: skip

    async def turn(self, text: str) -> list[tuple[str, Any]]:
        if self.ctx.counterparty.get("kind") == "brand_marketing":
            return await self._pitch_turn(text)
        return await self._manager_turn(text)

    # ---------------- manager ----------------

    async def _manager_turn(self, text: str) -> list[tuple[str, Any]]:
        low = text.lower()
        pend = self.data.get("pending")
        if pend and _yes(low) and not _has(low, ["don't", "do not", "no "]):
            self.data["pending"] = None
            if pend["kind"] == "launch":
                r = self.tool("launch_campaign", campaign=pend["id"], confirmed=True)
                if r.get("ok"):
                    return [("say", f"Launched: {r['messages_sent']} messages sent (simulated), expecting about {r['expected_orders']} orders. "
                                    "Shall I also ask Anchor to negotiate promo funding with PawPure?")]
                return [("say", f"The launch did not go through: {r.get('error')}")]
            if pend["kind"] == "task":
                r = self.tool("create_task", confirmed=True, **pend["args"])
                return [("say", "Done, Anchor has the promo-funding task." if r.get("ok") else f"The task failed: {r.get('error')}")]
        if pend and _has(low, [" no", "don't", "not now"]):
            self.data["pending"] = None
            return [("say", "Understood, I will hold it. Anything else?")]
        if _has(low, END):
            return [("say", "Great, I will keep an eye on it. Goodbye."), ("end", "Growth review done")]
        if _has(low, ["onboard"]) and self.stage == 0:
            r = self.tool("create_task", agent="beacon", counterparty_id="PAWPURE", goal="Complete the onboarding checklist for PawPure",
                          confirmed=True)  # fmt: skip
            self.stage = 1
            return [("say", "I have asked Beacon to run the onboarding call." if r.get("ok") else f"The task failed: {r.get('error')}")]
        if _has(low, ["approval", "pending"]):
            r = self.tool("list_approvals", status="pending")
            aps = r.get("approvals", [])
            self.data["approval"] = aps[0]["id"] if aps else None
            if not aps:
                return [("say", "There are no approvals pending.")]
            return [("say", f"{len(aps)} approvals pending. The first: {aps[0]['payload'].get('summary')}, rule {aps[0]['payload']['check']['label']}. Approve or reject?")]
        if _has(low, ["approve", "reject"]) and self.data.get("approval"):
            d = "reject" if "reject" in low else "approve"
            r = self.tool("decide_approval", approval_id=self.data["approval"], decision=d, confirmed=True)
            return [("say", f"Approval {d}d." if r.get("ok") else f"That did not work: {r.get('error')}")]
        if _has(low, ["pitch", "which brand", "sell to", "ad package", "who should"]):
            r = self.tool("pick_brands_to_pitch")
            top = (r.get("brands") or [{}])[0]
            h = self.tool("brand_ad_history", brand=top.get("brand", "PawPure"))
            best = h.get("best") or {}
            return [("say", f"I would pitch {top.get('brand')} first. {top.get('reasons', [''])[0]}, and {top.get('reasons', ['', ''])[1]}. "
                            f"Their best placement is {best.get('asset')} at {best.get('incremental_roas')}x incremental return. There are {r['unsold_slots']} "
                            f"slots unsold worth {r['unsold_value_text']}. Start a call with their marketing contact from the console and I will pitch a package.")]  # fmt: skip
        if _has(low, ["campaign", "customer", "segment", "whatsapp"]):
            s = self.tool("find_customer_segments", target="PAW-T1")
            top = (s.get("segments") or [{}])[0]
            ch = (top.get("best_channel") or {}).get("channel", "whatsapp")
            c = self.tool("draft_campaign", segment=top["segment_id"], product="PAW-T1", channel=ch)
            if not c.get("ok"):
                return [("say", f"I could not draft that: {c.get('error')}")]
            f = self.tool("forecast_campaign", campaign=c["campaign_id"])
            self.data["pending"] = {"kind": "launch", "id": c["campaign_id"]}
            return [("say", f"The best match is {top['name']}: {top['size']} customers. I drafted a {ch} message for {c['product']} at {c['offer']['pct']:g}% off, "
                            f"which keeps margin at {c['offer']['margin_after_pct']}%: \"{c['copy']['body']}\". Forecast: about {f['expected_orders']} orders and "
                            f"{f['expected_revenue_text']}. Shall I launch it?")]  # fmt: skip
        if _has(low, ["anchor", "promo", "funding", "vendor"]):
            plan = self.data.get("plan") or {}
            ask = next((a for a in plan.get("vendor_asks", []) if a["agent"] == "anchor" and a["type"] == "promo_funding"), None)
            args = {"agent": "anchor", "counterparty_id": ask["counterparty_id"] if ask else "PAWPURE",
                    "goal": ask["task_goal"] if ask else "Negotiate 5% promo funding with PawPure for the treats push"}  # fmt: skip
            self.data["pending"] = {"kind": "task", "args": args}
            return [("say", f"I will ask Anchor to call PawPure: {args['goal']} Confirm?")]
        if _has(low, ["lakh", "budget", "what should", "what do we do", "plan", "kya karein", "down"]) or _amount(low):
            budget = _amount(low) or 500_000
            p = self.tool("growth_plan", subcategory="treats", budget_inr=budget, horizon_weeks=4)
            if not p.get("ok"):
                return [("say", f"I could not build the plan: {p.get('error')}")]
            self.data["plan"] = p
            names = ", ".join(x["name"] for x in p["push_list"])
            top = p["budget_split"][:2]
            split = " and ".join(f"{calc.inr(x['budget_inr'])} on {x['asset']} for {x['brand']}" for x in top)
            e = p["expected"]
            ask = p["vendor_asks"][0] if p["vendor_asks"] else None
            risk = p["risks"][0] if p["risks"] else "no major risk"
            return [("say", f"Here is the plan for treats. {p['advice']} {p['target']['text']}. Push {len(p['push_list'])} SKUs: {names}. "
                            f"Biggest placements: {split}. Expected incremental revenue {e['incremental_revenue_text']}, about {e['covers_target_pct']}% of what we need. "
                            f"Vendor co-funding would be extra upside of about {p['vendor_cofunding']['upside_text']}, not counted above. "
                            f"Main risk: {risk} "
                            + (f"Vendor ask: {ask['ask']} " if ask else "") + "Want me to line up the PawPure pitch, a customer campaign, or the Anchor task?")]  # fmt: skip
        return [("say", "Understood. I can build a growth plan, pick brands to pitch, run a customer campaign, or hand a task to Anchor. Which one?")]

    # ---------------- brand pitch ----------------

    async def _pitch_start(self) -> list[tuple[str, Any]]:
        cp = self.ctx.counterparty
        brand = cp.get("org_id") or "PawPure"
        h = self.tool("brand_ad_history", brand=brand)
        self.data["brand"] = h.get("brand", brand)
        best = h.get("best") or {}
        worst = h.get("worst") or {}
        contact = (cp.get("name") or "").split("(")[-1].rstrip(")")
        txt = (f"Hello {contact}, Compass from the category team. {self.memory_hook()}I looked at your last six months with us: "
               f"{best.get('asset')} returned {best.get('incremental_roas')}x incremental on {calc.inr(best.get('spend_inr', 0))}, "
               f"at {calc.inr_full(best.get('cac_inr') or 0)} per new customer. I have a package built around what worked for you. "
               "What budget are you looking at for the next month?")  # fmt: skip
        self.data["worst"] = worst
        return [("say", txt)]

    async def _pitch_turn(self, text: str) -> list[tuple[str, Any]]:
        low = text.lower()
        brand = self.data["brand"]
        if _has(low, END) and not self.data.get("pkg"):
            return [("say", "Thank you for your time. Goodbye."), ("end", "Pitch call ended")]
        if self.stage == 3 and _yes(low):
            r = self.tool("book_assets", package=self.data["pkg"], confirmed=True)
            if not r.get("ok"):
                return [("say", f"I could not book it: {r.get('error')}")]
            self.stage = 4
            return [("say", f"I have held those {r['slots_held']} slots for you for 48 hours at {r['held_revenue_text']}. You will get a deal-summary email within minutes of this call "
                            "with a confirm link, and it is booked once you confirm. Thank you, goodbye."),
                    ("end", f"Held {r['slots_held']} slots for {r['held_revenue_text']}, awaiting the brand's email confirmation")]  # fmt: skip
        if _has(low, ["roi", "low", "didn't work", "did not work", "last time", "worked"]):
            pkg = self.data.get("pkg")
            if not pkg:
                return [("say", "Fair concern. Give me a budget and I will show you the placements that worked best for you, on incremental return, not raw.")]
            r = self.tool("build_asset_package", brand=brand, budget_inr=self.data["budget"], smaller_test=True)
            if not r.get("ok"):
                return [("say", r.get("error", "I could not build a test."))]
            self.data["test"] = r["package_id"]
            w = self.data.get("worst") or {}
            return [("say", f"That is fair. On {w.get('asset')} raw return looked like {w.get('roas')}x but only {w.get('incremental_roas')}x was incremental; this package avoids it. "
                            f"If you prefer, start with a test of {r['opening_price_text']}: {', '.join(i['label'] for i in r['items'])}, and we only continue if incremental return is at least 2x.")]  # fmt: skip
        pct = re.search(r"(\d+(?:\.\d+)?)\s*(?:%|percent|per cent)", low)
        if pct or _has(low, ["discount", "cheaper", "reduce", "better price"]):
            pkg = self.data.get("pkg")
            if not pkg:
                return [("say", "Let us settle the package first. What budget did you have in mind?")]
            d = float(pct.group(1)) if pct else 10.0
            r = self.tool("quote_package", package=pkg, discount_pct=d)
            if r.get("approval_required"):
                r2 = self.tool("quote_package", package=pkg, discount_pct=r["suggested_counter_discount_pct"])
                self.stage = 3
                return [("say", f"At {d:g}% off we would be below the lowest price I can offer on my own, so that needs my category manager's sign-off, a rate-card floor price decision; I will come back to you on it. "
                                f"What I can do right now is {r2.get('discount_pct'):g}% off, {r2.get('net_total_text')} for the package. Shall I hold it at that?")]  # fmt: skip
            self.stage = 3
            return [("say", f"I can do {d:g}% off: {r['net_total_text']} instead of {r['opening_price_text']}. Shall I hold those slots?")]
        amt = _amount(text)
        if amt or _has(low, ["budget", "package", "what do you"]):
            budget = amt or self.data.get("budget") or 150_000
            r = self.tool("build_asset_package", brand=brand, budget_inr=budget)
            if not r.get("ok"):
                return [("say", f"I could not build that: {r.get('error')}")]
            self.data["pkg"], self.data["budget"] = r["package_id"], budget
            by: dict[str, int] = {}
            for i in r["items"]:
                by[i["asset"]] = by.get(i["asset"], 0) + 1
            parts = ", ".join(f"{n} x {a}" for a, n in by.items())
            seg = next((i["target_segment"] for i in r["items"] if i.get("target_segment")), None)
            e = r["expected"]
            self.stage = 2
            return [("say", f"Here is what I would do for {r['opening_price_text']}: {parts}"
                            + (f", with the messaging sent to {seg['name'].lower()} ({seg['size']} customers)" if seg else "")
                            + f". Expected reach {e['reach_total']:,} impressions and messages, about {e['orders']} orders and {e['incremental_roas']}x incremental return, based on your own history. "
                              "How does that sound?")]  # fmt: skip
        if self.stage == 2 and _yes(low):
            r = self.tool("quote_package", package=self.data["pkg"], discount_pct=0)
            self.stage = 3
            return [("say", f"Then to confirm: the package for {r['net_total_text']}. Shall I hold those slots?")]
        if _has(low, END):
            return [("say", "Thank you for your time. Goodbye."), ("end", "Pitch call ended")]
        return [("say", "Understood. Tell me your budget and I will put a package together.")]

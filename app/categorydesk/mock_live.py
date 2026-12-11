"""Offline stand-in for Gemini Live: same run_call() interface as live.py, no key, no audio.

Accepts typed text turns (audio frames are ignored), produces agent transcript text, runs the REAL tools
(real DB writes, events, approvals, memory), and drives scripted conversations by keyword.
"""

from __future__ import annotations

import re
import time
from datetime import date, timedelta
from typing import Any

from . import memory
from .packs import get_pack
from .session import CallContext, Transcriber, iter_client
from .store import get_store
from .tools import common


def _open_po(where: dict) -> dict | None:
    return next((p for p in get_store().find("purchase_orders", where, order_by="id") if p["status"] != "grn_done"), None)

END_WORDS = ("bye", "dhanyavaad", "dhanyawad", "thank", "shukriya", "alvida", "that's all")
YES_WORDS = ("haan", "yes", "ok", "theek", "sahi", "kar do", "kardo", "done", "confirm")


def _has(text: str, words: tuple[str, ...] | list[str]) -> bool:
    t = f" {text.lower()} "
    return any(w in t for w in words)


def _is_yes(text: str) -> bool:
    return _has(text, YES_WORDS) or text.strip().lower() in ("ha", "han", "y")


def _next_friday() -> str:
    d = date.today()
    d += timedelta(days=(4 - d.weekday()) % 7 or 7)
    return d.isoformat()


INSIGHT_TAGS = {
    "launch": ("launch", "naya", "new range", "new product", "new pack"),
    "pricing": ("price", "rate", "daam", "mehenga"),
    "supply_risk": ("shortage", "raw material", "capacity", "supply", "kami"),
    "festive": ("diwali", "festive", "pongal", "festival", "sankranti", "christmas"),
    "competition": ("competitor", "offline", "market mein", "dusre brand"),
    "target": ("target", "goal", "growth", "badhana"),
}
_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "somvar", "mangal", "budh", "guru", "shukr")


class Script:
    """Per-agent scripted behaviour. Tools go through common.run_tool (real writes, events, approvals)."""

    def __init__(self, ctx: CallContext):
        self.ctx = ctx
        self.stage = 0
        self.data: dict[str, Any] = {}
        self.si = ""  # the system instruction (carries the preloaded insight, like the real model sees it)
        self.promises: list[tuple[str, str, str]] = []  # (direction, text, due) made on this call
        self.mtg = 0  # leadership meeting sub-dialogue: 0 none, 1 waiting for a slot, 2 waiting for the yes
        self.asked_back = False

    # ---- relationship helpers (insight exchange, promises, leadership meeting) ----
    def warm(self) -> str:
        """Warm opener from the relationship profile: how they like to be addressed plus one personal note."""
        from .relationships import profile

        p = profile(self.ctx.counterparty["id"])
        if not p:
            return ""
        who = p["address_as"] or self.ctx.counterparty["name"].split(" (")[0]
        note = (p["notes"] or [""])[0]
        theirs = p["promises_open"]["theirs"]
        out = f"Haan ji, namaste {who}! Kaise hain?"
        if note and self.ctx.counterparty["kind"] in ("vendor", "brand"):
            out += f" Aapne bataya tha: {note.rstrip('.')}. Woh kaisa chal raha hai?"
        if theirs:
            out += f" Aur {theirs[0]['text'].lower()} ka kya raha?"
        return out + " "

    def insight_say(self) -> str:
        import re as _re

        m = _re.search(r"Insight to share this call[^:]*: (.+)", self.si)
        a = _re.search(r"ask them for one insight back, naturally: (.+?)\. When", self.si)
        if not m:
            return ""
        self.asked_back = True
        self.tool("share_insight", vendor=self.ctx.counterparty.get("org_id") or self.ctx.counterparty["id"])
        return f" Ek baat share karun: {m.group(1).strip()} Aap bhi bataiye, {a.group(1) if a else 'koi plan'}?"

    def learn(self, text: str) -> list[tuple[str, Any]]:
        """If the vendor just told us something useful, save it as a tagged insight."""
        if not self.asked_back or self.ctx.counterparty["kind"] not in ("vendor", "brand"):
            return []
        low = text.lower()
        for tag, words in INSIGHT_TAGS.items():
            if any(w in low for w in words):
                self.asked_back = False
                self.tool("log_vendor_insight", vendor=self.ctx.counterparty["id"], tag=tag, text=text.strip()[:200])
                return [("say", f"Achha, ye note kar liya ({tag.replace('_', ' ')}). Shukriya batane ke liye!")]
        return []

    async def offer_meeting(self) -> list[tuple[str, Any]]:
        if self.ctx.counterparty["kind"] not in ("vendor", "brand"):
            return []
        r = self.tool("relationship_readiness", vendor=self.ctx.counterparty["id"])
        if not (r.get("ok") and r.get("propose_meeting")):
            return []
        self.mtg = 1
        self.data["mtg_purpose"] = "annual growth plan with leadership" if r["verdict"] == "ready" else "reset and repair the partnership"
        return [("say", "Ek aur baat: hamare category head aur aapke founder ya sales head ke beech ek chhoti meeting rakhein? Kaunsa din aur time theek rahega?")]

    def pending_meeting_say(self) -> str:
        """The category manager asked Compass for a leadership meeting and gave us the task of agreeing the time."""
        from .relationships import pending_meeting

        cp = self.ctx.counterparty
        if cp["kind"] not in ("vendor", "brand") or not (self.ctx.task and "leadership meeting" in self.ctx.task["goal"]):
            return ""
        m = pending_meeting(cp.get("org_id") or "")
        if not m:
            return ""
        self.mtg = 2
        self.data["mtg_slot"], self.data["mtg_purpose"] = m["slot"], m["purpose"]
        return (f" Ek khaas baat: hamare category head aapke founder ya sales head se milna chahte hain, {m['purpose']}. "
                f"{m['slot']} theek rahega? Haan bol dijiye, ya koi aur din aur time bata dijiye.")

    def meeting_turn(self, text: str) -> list[tuple[str, Any]] | None:
        low = text.lower()
        if self.mtg == 1:
            if _has(low, ["nahi", "no ", "abhi nahi"]) and not re.search(r"\d", low):
                self.mtg = 0
                return [("say", "Koi baat nahi, baad mein dekhte hain.")]
            if re.search(r"\d", low) or any(d in low for d in _WEEKDAYS):
                self.data["mtg_slot"] = text.strip()
                self.mtg = 2
                return [("say", f"Toh {text.strip()} par leadership meeting pakki karun? Haan bol dijiye.")]
            return [("say", "Kaunsa din aur time rakhein?")]
        if self.mtg == 2:
            if not _is_yes(low) and (re.search(r"\d", low) or any(d in low for d in _WEEKDAYS)):  # they counter with another time
                self.data["mtg_slot"] = text.strip()
                return [("say", f"Toh {text.strip()} par leadership meeting pakki karun? Haan bol dijiye.")]
            self.mtg = 0
            if _is_yes(low):
                r = self.tool("propose_leadership_meeting", vendor=self.ctx.counterparty["id"], purpose=self.data["mtg_purpose"],
                              slot=self.data["mtg_slot"], confirmed=True)  # fmt: skip
                self.promises.append(("ours", "Send the meeting invite and agenda", ""))
                return [("say", "Meeting pakki, invite bhej denge." if r.get("ok") else f"Meeting nahi ho payi: {r.get('error')}")]
            return [("say", "Theek hai, abhi rehne dete hain.")]
        return None

    def closing(self, goodbye: str, hint: str) -> list[tuple[str, Any]]:
        """Restate what each side promised, log it, then goodbye and end."""
        out: list[tuple[str, Any]] = []
        if self.promises:
            ours = [p for p in self.promises if p[0] == "ours"]
            theirs = [p for p in self.promises if p[0] == "theirs"]
            bits = []
            if ours:
                bits.append("hum: " + "; ".join(p[1] for p in ours))
            if theirs:
                bits.append("aap: " + "; ".join(p[1] for p in theirs))
            out.append(("say", "Ek baar dohra dun: " + ", ".join(bits) + "."))
            for d, t, due in self.promises:
                self.tool("log_promise", counterparty=self.ctx.counterparty["id"], direction=d, text=t, due=due)
        out += [("say", goodbye), ("end", hint)]
        return out

    def tool(self, name: str, **args: Any) -> dict[str, Any]:
        return common.run_tool(self.ctx, name, args)

    doc_notice: dict[str, Any] | None = None  # a document photo was read (docs_api.py): its follow-up writes wait for the caller's yes

    def doc_turn(self, text: str) -> list[tuple[str, Any]] | None:
        """The caller answers the agent's read-back of an uploaded document's result: a yes runs the writes, anything else drops them."""
        notice, self.doc_notice = self.doc_notice, None
        acts = (notice or {}).get("actions") or []
        if not acts:
            return None
        if not _is_yes(text) or _has(text.lower(), ["nahi", "no "]):
            return [("say", "Theek hai, maine kuch record nahi kiya.")]
        out: list[tuple[str, Any]] = []
        for name, args in acts:
            r = self.tool(name, **args)
            if r.get("approval_required"):
                out.append(("say", f"Ye manager ke OK ke liye bhej diya hai, {r['label']}."))
            elif r.get("ok"):
                out.append(("say", {"mark_doc_received": "Document received mark kar diya.", "set_onboarding_status": "Main manager ko approval recommend kar dunga.",
                                    "flag_short_shipment": "Short shipment log kar diya.", "update_dispatch": "Dispatch note kar liya."}.get(name, "Ho gaya.")))
            else:
                out.append(("say", f"Record nahi ho paya: {r.get('error')}"))
        return out

    async def start(self) -> list[tuple[str, Any]]:
        raise NotImplementedError

    async def turn(self, text: str) -> list[tuple[str, Any]]:
        raise NotImplementedError

    def memory_hook(self) -> str:
        mem = memory.load(self.ctx.counterparty["id"])
        for c in mem["open_commitments"]:
            return f"Pichli baar aapne bola tha: {c['text']} (due {c.get('due') or 'tay nahi'}), uska kya raha? "
        return ""


class HarborScript(Script):
    async def start(self):
        cp = self.ctx.counterparty
        po = None
        if cp["kind"] == "driver":
            po = _open_po({"driver_id": cp["id"]})
        elif cp["kind"] in ("vendor", "brand"):
            po = _open_po({"vendor_id": cp.get("org_id")})
        po = po or _open_po({})
        self.data["po"] = po["id"] if po else "PO-2041"
        r = self.tool("get_po", po_id=self.data["po"])
        self.data["qty"] = r.get("po", {}).get("qty_ordered")
        slot = r.get("slot") or {}
        if cp["kind"] == "warehouse":
            return [("say", f"{self.warm()}Harbor bol raha hoon. Aaj ka {slot.get('start', '')} wala slot hai. "
                            "Gaadi aane par GRN ke liye quantity bata dena.")]  # fmt: skip
        return [("say", f"{self.warm()}{self.memory_hook()}Harbor bol raha hoon, Category Desk se. Aapka "
                        f"{self.data['po']} ka {slot.get('start', 'tay')} baje ka slot hai. Kab tak pahunch rahe hain?"
                        f"{self.insight_say()}")]  # fmt: skip

    async def turn(self, text: str):
        po = self.data["po"]
        low = text.lower()
        if (mt := self.meeting_turn(text)) is not None:
            return mt
        if (lr := self.learn(text)):
            return lr
        nums = [int(n) for n in re.findall(r"\d+", text)]
        if self.ctx.counterparty["kind"] == "warehouse" and nums and _has(low, ["grn", "aaye", "received", "utare", "cartons"]):
            r = self.tool("record_grn", po_id=po, qty_received=nums[0], confirmed=True)  # received < ordered is handled by the tool
            if r.get("approval_required"):
                return [("say", f"{nums[0]} cartons ka GRN manager ke OK par hai, {r['label']}. Unko bhej diya.")]
            return [("say", f"GRN {nums[0]} cartons ka record kar diya. Dhanyavaad!")]
        if re.search(r"\b80\b", text):
            r = self.tool("flag_short_shipment", po_id=po, qty_actual=80, confirmed=True)
            out = []
            if r.get("approval_required"):
                out.append(("say", f"80 cartons note kiye. Order {self.data['qty']} ka tha, yaani {r.get('short_pct')}% kam. "
                                   f"Ye limit se zyada hai, {r['label']}, isliye manager ke OK ke liye bhej diya hai."))  # fmt: skip
            else:
                out.append(("say", "80 cartons note kar liye."))
            self.tool("notify_warehouse", po_id=po, message="New slot and 80 cartons (short shipment); please do GRN on arrival.", confirmed=True)  # fmt: skip
            out.append(("say", "Warehouse ko bhi naya slot aur quantity bata diya. Aur kuch?"))
            self.promises.append(("ours", "Warehouse is told the new slot and quantity", ""))
            self.stage = 3
            return out + await self.offer_meeting()
        if self.stage == 1 and _is_yes(low):
            r = self.tool("reschedule_slot", po_id=po, slot_id=self.data["slot"], confirmed=True)
            if r.get("ok"):
                self.stage = 2
                self.promises.append(("theirs", f"Reach the dock for the {r['new_slot'][:5]} slot", r.get("date", "")))
                return [("say", f"Ho gaya, {po} ab {r['new_slot']} par hai. Aur gaadi mein kitne cartons hain?")]
            return [("say", f"Slot nahi ho paya: {r.get('error')}")]
        if _has(low, ["traffic", "late", "jam"]) or re.search(r"\b11\b", low):
            r = self.tool("get_free_slots", not_before="11:00")
            slots = r.get("free_slots", [])
            if not slots:
                return [("say", "Abhi koi free slot nahi hai, manager ko batata hoon.")]
            self.data["slot"] = slots[0]["id"]
            self.stage = 1
            return [("say", f"Theek hai, traffic hai toh {slots[0]['start']} ka slot free hai. "
                            f"Main {po} ko {slots[0]['start']} par shift kar dun? Haan bol dijiye.")]  # fmt: skip
        if _has(low, END_WORDS):
            return self.closing("Dhanyavaad, safe driving! Namaste.", "Slot and quantity handled")
        return [("say", "Maaf kijiye, awaaz saaf nahi aayi. Dobara bolenge?")]


class BeaconScript(Script):
    async def start(self):
        brand = self.ctx.counterparty["name"].split(" (")[0]
        self.data["brand"] = brand
        self.tool("get_application", application=brand)
        r = self.tool("get_doc_checklist", application=brand)
        self.data["missing"] = (r.get("missing") or [None])[0]
        miss = self.data["missing"]
        txt = f"{self.warm()}{self.memory_hook()}Main Beacon hoon, Category Desk se. {brand} ki application ke baare mein call kiya hai. "
        txt += (f"Aapke baaki saare documents aa gaye hain, bas {miss.replace('_', ' ')} missing hai. Kab tak bhej sakte hain?"
                if miss else "Aapke saare documents aa gaye hain, bahut badhiya.")  # fmt: skip
        return [("say", txt + self.pending_meeting_say())]

    async def turn(self, text: str):
        low = text.lower()
        brand, miss = self.data["brand"], self.data.get("missing")
        if (mt := self.meeting_turn(text)) is not None:
            return mt
        if (lr := self.learn(text)):
            return lr
        if _has(low, END_WORDS):
            return self.closing("Dhanyavaad, jaldi baat karte hain!", "Onboarding checklist reviewed")
        if miss and self.stage == 0 and (_has(low, ["friday", "shukravar", "parso", "kal", "promise", "bhej", "by"]) or _is_yes(low)):
            due = _next_friday()
            r = self.tool("mark_doc_promised", application=brand, doc=miss, due_date=due, confirmed=True)
            s = self.tool("set_onboarding_status", application=brand, status="conditional", confirmed=True)
            self.stage = 1
            if r.get("ok") and s.get("ok"):
                self.promises.append(("theirs", f"Send {miss.replace('_', ' ')}", due))
                return [("say", f"Theek hai, {miss.replace('_', ' ')} {due} tak aayega, maine note kar liya. "
                                f"Application abhi conditional hai.{self.insight_say()}")] + await self.offer_meeting()  # fmt: skip
            msg = s.get("message") or s.get("error") or r.get("error")
            return [("say", f"Note karne mein dikkat: {msg}")]
        return [("say", "Samajh gaya. Document ke liye koi tareekh bata sakte hain, jaise Friday?")]


class AnchorScript(Script):
    async def start(self):
        v = self.ctx.counterparty.get("org_id") or get_pack().ids["new_vendor"]
        r = self.tool("get_vendor_terms", vendor=v)
        self.tool("get_targets")
        self.data["vendor"] = v
        t = r.get("terms") or {}
        self.data["terms"] = t
        name = self.ctx.counterparty["name"].split(" (")[0]
        return [("say", f"{self.warm()}{self.memory_hook()}Anchor bol raha hoon. {name} ke terms par baat karni hai. "
                        f"Aapka current offer {t.get('margin_pct')}% margin aur {t.get('credit_days')} din credit hai. "
                        f"Aap kya sochte hain?{self.insight_say()}{self.pending_meeting_say()}")]  # fmt: skip

    def _parse(self, text: str) -> dict[str, Any]:
        t = self.data["terms"]
        low = text.lower()
        pcts = [float(x) for x in re.findall(r"(\d+(?:\.\d+)?)\s*(?:%|percent)", low)]
        promo = re.search(r"(\d+(?:\.\d+)?)\s*(?:%|percent)?\s*promo", low)
        credit = re.search(r"(\d+)\s*(?:din|days?)", low)
        return {
            "margin_pct": pcts[0] if pcts else t.get("margin_pct"),
            "credit_days": int(credit.group(1)) if credit else t.get("credit_days"),
            "moq_units": t.get("moq_units"),
            "promo_funding_pct": float(promo.group(1)) if promo else (5.0 if "promo" in low else 0.0),
        }

    async def turn(self, text: str):
        low = text.lower()
        v = self.data["vendor"]
        if (mt := self.meeting_turn(text)) is not None:
            return mt
        if (lr := self.learn(text)):
            return lr
        if _has(low, END_WORDS):
            return self.closing("Dhanyavaad, baat karke accha laga.", "Terms discussed")
        if self.stage == 1 and _is_yes(low) and not re.search(r"\d", text):
            o = self.data["offer"]
            r = self.tool("record_agreement", vendor=v, confirmed=True, **o)
            self.stage = 2
            lv = self.data.get("levers") or []
            if lv:  # win-win: log what each side gave
                self.tool("log_concession", vendor=v, direction="given", what=lv[0]["we_give"])
            if o["margin_pct"] > (self.data["terms"].get("margin_pct") or 0):
                self.tool("log_concession", vendor=v, direction="received", what=f"margin raised to {o['margin_pct']}%")
            if r.get("approval_required"):
                self.promises.append(("ours", "Revert once the manager decides on credit days", ""))
                return [("say", f"Isme {o['credit_days']} din credit limit se zyada hai, {r['label']}. Ye manager ke OK ke liye bhej diya hai. "
                                "OK aate hi aapko batayenge.")] + await self.offer_meeting()  # fmt: skip
            self.promises.append(("ours", "Send the signed terms recap", ""))
            return [("say", f"Terms record ho gaye: {o['margin_pct']}% margin, {o['credit_days']} din credit.")] + await self.offer_meeting()
        if re.search(r"\d", text):
            o = self._parse(text)
            self.data["offer"] = o
            r = self.tool("evaluate_offer", vendor=v, **o)
            self.stage = 1
            lim = "limits ke andar hai" if r.get("within_limits") else "limits se bahar hai"
            cap = r["counter_suggestion"]["credit_days"]
            wl = self.tool("get_trade_levers", vendor=v, margin_pct=o["margin_pct"])
            self.data["levers"] = wl.get("package", [])
            trade = (f" Margin gap {wl['gap_pts']} point ka hai; main badle mein {wl['package'][0]['we_give']} de sakta hoon. "
                     if wl.get("package") and wl.get("gap_pts") else " ")  # fmt: skip
            return [("say", f"Aapka offer {o['margin_pct']}% margin, {o['credit_days']} din credit, {lim}. Hamara target {r['margin_target_pct']}% margin hai.{trade}"
                            f"Kya main {o['margin_pct']}% margin, {o['promo_funding_pct']}% promo funding aur {o['credit_days']} din credit record kar dun? "
                            f"(Credit ki limit {cap} din hai.)")]  # fmt: skip
        return [("say", "Theek hai, aap apna offer bataiye: margin, credit days, MOQ.")]


class CompassScript(Script):
    async def start(self):
        m = self.tool("get_category_metrics", subcategory=get_pack().demo["mock_subcategory"])
        g = self.tool("find_assortment_gaps")
        a = self.tool("list_brand_applications", status="new")
        sub = (m.get("subcategories") or [{}])[0]
        gap = (g.get("gaps") or [{}])[0]
        brands = ", ".join(x["brand"] for x in a.get("applications", []))
        self.data["brand"] = (a.get("applications") or [{"brand": get_pack().demo["applications"][0][1]}])[0]["brand"]
        return [("say", f"Namaste! Compass bol raha hoon. {sub.get("subcategory", "category").replace("_", " ").title()} category {sub.get('latest_growth_pct')}% par hai pichhle hafte. "
                        f"Gap {gap.get('subcategory', '').replace('_', ' ')} mein hai: hamara share {gap.get('our_share_pct')}%, market {gap.get('market_share_pct')}%. "
                        f"Naye applications: {brands}. Kya karein?")]  # fmt: skip

    async def turn(self, text: str):
        low = text.lower()
        if _has(low, END_WORDS):
            return [("say", "Theek hai, namaste!"), ("end", "Growth review done")]
        if _has(low, ["onboard"]) and self.stage == 0:
            r = self.tool("create_task", agent="beacon", counterparty_id=get_pack().ids["default_brand_cp"],
                          goal=f"Complete onboarding checklist for {self.data['brand']}", confirmed=True)  # fmt: skip
            self.stage = 1
            return [("say", "Beacon ko onboarding call ka task de diya." if r.get("ok") else f"Task nahi bana: {r.get('error')}")]
        if _has(low, ["approval", "pending"]):
            r = self.tool("list_approvals", status="pending")
            aps = r.get("approvals", [])
            self.data["pending"] = aps[0]["id"] if aps else None
            if not aps:
                return [("say", "Koi approval pending nahi hai.")]
            return [("say", f"{len(aps)} approval pending hain. Pehla: {aps[0]['payload'].get('summary')} ({aps[0]['payload']['check']['label']}). Approve ya reject?")]
        if _has(low, ["approve", "reject"]) and self.data.get("pending"):
            d = "reject" if "reject" in low else "approve"
            r = self.tool("decide_approval", approval_id=self.data["pending"], decision=d, confirmed=True)
            return [("say", f"Approval {d} ho gaya." if r.get("ok") else f"Nahi hua: {r.get('error')}")]
        return [("say", "Samajh gaya. Onboard karna hai ya approvals dekhne hain?")]


SCRIPTS = {"harbor": HarborScript, "beacon": BeaconScript, "anchor": AnchorScript, "compass": CompassScript}
from .growth.mock_script import GrowthCompassScript  # noqa: E402


class MeetingCompassScript(GrowthCompassScript):
    """Growth Compass plus 'set up a meeting with <vendor>' and 'brief me for the <vendor> meeting' (SPEC: meetings both ways)."""

    def _vendor_in(self, low: str) -> dict | None:
        return next((v for v in get_store().find("vendors", order_by="id") if v["name"].lower() in low or v["id"].lower() in low), None)

    async def turn(self, text: str) -> list[tuple[str, Any]]:
        if self.ctx.counterparty.get("kind") == "brand_marketing":
            return await super().turn(text)
        low = text.lower()
        mt = self.data.get("meeting")  # {"vendor", "slots", "stage", "slot"}
        if mt and mt["stage"] == "pick":
            if _has(low, ["no ", "not now", "don't", "cancel"]) and not _is_yes(low):
                self.data["meeting"] = None
                return [("say", "Understood, I will leave the meeting for now.")]
            pick = next((s for s in mt["slots"] if any(w in low for w in s["label"].lower().replace(",", "").split()[:1])), None) or mt["slots"][0]
            mt.update(stage="confirm", slot=pick)
            return [("say", f"To confirm: a leadership meeting with {mt['name']}, {pick['label']}, purpose: {mt['purpose']}. "
                            f"{mt['agent'].title()} will agree the time with their contact. Shall I set it up?")]
        if mt and mt["stage"] == "confirm":
            self.data["meeting"] = None
            if _is_yes(low):
                r = self.tool("request_leadership_meeting", vendor=mt["vendor_id"], purpose=mt["purpose"], slots=mt["slot"]["label"], confirmed=True)
                return [("say", r["message"] + " I will prepare the brief and the deck outline." if r.get("ok") else f"That did not work: {r.get('error')}")]
            return [("say", "Understood, I will not set it up.")]
        v = self._vendor_in(low)
        if v and _has(low, ["meeting", "meet "]) and _has(low, ["brief", "prepare", "prep", "deck", "present"]):
            r = self.tool("meeting_brief", vendor=v["id"])
            p = (r.get("presentation") or {}) if r.get("ok") else {}
            if not p:
                return [("say", f"I could not prepare it: {r.get('error')}")]
            sl = "; ".join(f"{i + 1}, {x['title']}" for i, x in enumerate(p["slides"]))
            return [("say", f"{r['headline']} The deck has {len(p['slides'])} slides: {sl}. The ask to close on: {p['the_ask']} "
                            f"I have also listed {len(p['likely_questions'])} likely questions with answers in the brief.")]  # fmt: skip
        if v and _has(low, ["meeting", "meet "]) and _has(low, ["set up", "setup", "schedule", "arrange", "fix", "book", "organise", "organize", "ask"]):
            r = self.tool("suggest_meeting_slots", vendor=v["id"], when=text)
            if not r.get("ok") or r.get("existing_meeting"):
                return [("say", f"There is already a meeting planned with {v['name']}." if r.get("existing_meeting") else f"I could not check: {r.get('error')}")]
            purpose = "annual growth plan with leadership" if r["readiness"] == "ready" else "reset and strengthen the partnership"
            self.data["meeting"] = {"vendor_id": v["id"], "name": v["name"], "slots": r["slots"], "stage": "pick", "purpose": purpose,
                                    "agent": r["vendor_agent"]}  # fmt: skip
            ready = {"ready": "The relationship is ready for a step up", "needs_attention": "The relationship needs attention, so a leadership meeting would help",
                     "not_yet": "The relationship is not quite ready for a leadership meeting yet, but you can still go ahead"}[r["readiness"]]
            return [("say", f"{ready} (health {r['health_score']}/100). These slots suit their contact: " + "; ".join(s["label"] for s in r["slots"]) + ". Which one?")]
        return await super().turn(text)


SCRIPTS["compass"] = MeetingCompassScript  # growth plan, ad sales, customer campaigns and leadership meetings (English, SPEC section 10)


async def run_call(ws, ctx: CallContext, system_instruction: str, opening: str) -> None:
    script = SCRIPTS[ctx.agent](ctx)
    script.si = system_instruction
    tr = Transcriber(ctx)
    sent = 0

    async def send(msg: dict) -> None:
        if ctx.send:
            await ctx.send(msg)

    async def perform(actions: list[tuple[str, Any]]) -> bool:
        nonlocal sent
        for kind, val in actions:
            if kind == "end":
                common.run_tool(ctx, "end_call", {"summary_hint": val})
        for tc in ctx.tool_calls[sent:]:
            await send({"type": "tool", "name": tc["name"], "args": tc["args"], "result": tc["result"]})
        sent = len(ctx.tool_calls)
        for kind, val in actions:
            if kind == "say":
                await tr.delta("agent", val)
                await tr.finish("agent")
        return ctx.ended

    async def inject(notice: dict[str, Any]) -> None:
        script.doc_notice = notice
        await tr.delta("agent", notice["say"])
        await tr.finish("agent")

    ctx.inject = inject
    if await perform(await script.start()):
        return
    async for kind, data in iter_client(ws):
        if kind == "stop":
            break
        if kind != "text":
            continue  # audio frames are accepted and ignored
        t0 = time.monotonic()
        ctx.transcript.append({"role": "caller", "text": data})  # typed turns are not echoed back
        actions = (script.doc_turn(data) if getattr(script, "doc_notice", None) else None) or await script.turn(data)
        await send({"type": "latency", "ms": max(1, int((time.monotonic() - t0) * 1000))})
        if await perform(actions):
            break

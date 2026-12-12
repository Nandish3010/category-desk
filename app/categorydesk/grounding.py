"""Never act without understanding: a write on a vendor-facing live call must be backed by what the caller actually said.

Rule (checked in code, in tools.common.run_tool, when ctx.require_evidence is set, i.e. on live vendor calls):
- every number in the write (cartons, margin, days, MOQ ...) appears in the caller's own words, OR the agent read it back and the
  caller then said a clear yes (a yes word in any supported language);
- there is at least one caller utterance at all.
If not, the write is refused and the agent is told to ask again in the caller's language.
"""

from __future__ import annotations

import re
from typing import Any

from . import untrusted

NUMERIC_ARGS = ("qty_dispatched", "qty_actual", "qty_received", "qty_cartons", "margin_pct", "credit_days", "moq_units", "promo_funding_pct")

YES_WORDS = {
    # Hindi / Hinglish, English
    "haan", "han", "ha", "haanji", "ji", "jee", "yes", "yeah", "yep", "ok", "okay", "theek", "thik", "sahi", "bilkul", "correct", "right",
    "sure", "done", "agreed", "fine", "confirm", "confirmed", "kar", "kardo", "accha", "acha", "achha",
    # Kannada, Tamil, Telugu, Malayalam, Marathi, Bengali, Gujarati (Roman) 
    "houdu", "hauda", "howdu", "sari", "sariyaagide", "aam", "amam", "seri", "sariyaana", "avunu", "avnu", "oppukunta", "shari", "athe", "ariyam",
    "ho", "hoy", "hoye", "haa", "hā", "hobe", "ಹೌದು", "ಸರಿ", "ಆಯ್ತು", "ಹೂಂ", "ஆம்", "சரி", "అవును", "సరే", "ശരി", "അതെ", "होय", "हो", "हाँ", "हां", "ठीक", "जी", "হ্যাঁ", "ঠিক", "હા", "બરાબર",
}  # fmt: skip
NATIVE_YES = ("ಹೌದು", "ಸರಿ", "ಆಯ್ತು", "ಆಯಿತು", "ಹೂಂ", "ஆம்", "ஆமா", "சரி", "అవును", "సరే", "ఓకే", "ശരി", "അതെ", "ഉവ്വ്", "ഓകെ", "होय", "हो", "हाँ", "हां",
              "ठीक", "बरोबर", "जी", "হ্যাঁ", "ঠিক", "હા", "બરાબર", "ઠીક")  # fmt: skip
YES_WORDS |= {"deal", "sounds", "good", "please", "go", "ahead", "proceed", "absolutely", "certainly", "alright", "yup", "ji", "sahi", "perfect", "great"}
CLOSING = ("bye", "goodbye", "thanks", "thank", "dhanyavaad", "dhanyawad", "dhanyavad", "shukriya", "namaste", "namaskar", "namaskara", "nandi", "nanri", "nandri",
           "alvida", "cheers", "ttyl", "tata", "later", "bas", "ಧನ್ಯವಾದ", "ಬೈ", "ನಮಸ್ಕಾರ", "நன்றி", "ధన్యవాదాలు", "നന്ദി", "ബൈ", "धन्यवाद", "आभार", "बाय",
           "नमस्ते", "ধন্যবাদ", "આભાર", "બાય", "that's all", "thats all", "nothing else", "nothing more", "no, that's it", "that is all")  # fmt: skip
NO_WORDS = {"no", "nahi", "nahin", "nope", "na", "illa", "ಇಲ್ಲ", "இல்லை", "కాదు", "അല്ല", "नाही", "नहीं"}

_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "twenty": 20,
    "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90, "hundred": 100,
    "ek": 1, "do": 2, "teen": 3, "char": 4, "paanch": 5, "panch": 5, "chhe": 6, "saat": 7, "aath": 8, "nau": 9, "das": 10, "bees": 20,
    "tees": 30, "chalis": 40, "pachas": 50, "saath": 60, "sattar": 70, "assi": 80, "nabbe": 90, "sau": 100,
    "ondu": 1, "eradu": 2, "mooru": 3, "nalku": 4, "aidu": 5, "hattu": 10, "ippattu": 20, "muvattu": 30, "nooru": 100,
    "onnu": 1, "rendu": 2, "moonu": 3, "naalu": 4, "anju": 5, "pathu": 10, "noor": 100, "nooru.": 100,
}  # fmt: skip


NATIVE_NUMBERS = {  # substring match (inflected forms such as ಹನ್ನೊಂದಕ್ಕೆ still contain the stem)
    "ಹತ್ತ": 10, "ಹನ್ನೊಂದ": 11, "ಇಪ್ಪತ್ತ": 20, "ಮೂವತ್ತ": 30, "ನಲವತ್ತ": 40, "ಐವತ್ತ": 50, "ಅರವತ್ತ": 60, "ಎಪ್ಪತ್ತ": 70, "ಎಂಬತ್ತ": 80, "ತೊಂಬತ್ತ": 90, "ನೂರ": 100,
    "പത്ത": 10, "പതിനൊന്ന": 11, "ഇരുപത": 20, "മുപ്പത": 30, "നാല്പത": 40, "അമ്പത": 50, "അറുപത": 60, "എഴുപത": 70, "എൺപത": 80, "തൊണ്ണൂറ": 90, "നൂറ": 100,
    "दस": 10, "ग्यारह": 11, "बीस": 20, "तीस": 30, "चालीस": 40, "पचास": 50, "साठ": 60, "सत्तर": 70, "अस्सी": 80, "नब्बे": 90, "सौ": 100, "पच्चीस": 25,
    "பத்து": 10, "இருபது": 20, "முப்பது": 30, "எண்பது": 80, "நூறு": 100, "పది": 10, "ఎనభై": 80, "వంద": 100,
}  # fmt: skip


def _norm_num(v: Any) -> str | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return str(int(f)) if f == int(f) else f"{f:g}"


# Hinglish number words that are also English words: counted only with a digit or another Hindi token in the utterance
AMBIGUOUS_WORDS = {"do", "teen", "das", "char", "nau"}
_HINDI_CONTEXT = {"ek", "paanch", "panch", "chhe", "saat", "aath", "bees", "tees", "chalis", "pachas", "sattar", "assi", "nabbe", "sau", "dhai", "sadhe", "aur",
                  "haan", "han", "ji", "nahi", "nahin", "hai", "hain", "ho", "kar", "karo", "kardo", "bhej", "bhejo", "dena", "do", "theek", "thik", "accha", "acha",
                  "carton", "peti", "gaadi", "kal", "aaj", "abhi", "kitna", "kitne", "mat", "bas", "bilkul", "sahi"} - AMBIGUOUS_WORDS


def numbers_in(text: str) -> set[str]:
    out = {_norm_num(m.replace(",", "")) for m in re.findall(r"\d[\d,]*(?:\.\d+)?", text or "")}
    words = re.findall(r"[a-zA-Z]+", (text or "").lower())
    hindi_ctx = bool(out - {None}) or bool(set(words) & _HINDI_CONTEXT) or bool(re.search(r"[\u0900-\u097F]", text or ""))
    for w in words:
        if w in _WORDS and (w not in AMBIGUOUS_WORDS or hindi_ctx):
            out.add(str(_WORDS[w]))
    # "half"-style hundreds in Hindi ("dhai sau" = 250, "sadhe teen sau" = 350, "do sau" = 200): add products of unit * sau/hundred
    toks = re.findall(r"[a-zA-Z]+", (text or "").lower())
    for i, w in enumerate(toks):
        if w in ("sau", "hundred", "nooru") and i > 0 and toks[i - 1] in _WORDS and _WORDS[toks[i - 1]] < 10:
            out.add(str(_WORDS[toks[i - 1]] * 100))
        if w == "sau" and i > 0 and toks[i - 1] == "dhai":
            out.add("250")
    for w, v in NATIVE_NUMBERS.items():
        if w in (text or ""):
            out.add(str(v))
    out.discard(None)
    return {x for x in out if x}


def _tokens(low: str) -> set[str]:
    return set(re.findall(r"[\w\u0900-\u0DFF]+", low))


NEGATORS = {"not", "dont", "nahi", "nahin", "mat", "never", "cannot", "cant"}


def _yes_word_tokens(low: str) -> list[str]:
    """Yes words in order, minus any with a negator ("not", "don't", "n't", "nahi", "mat") within the 2 words before them."""
    seq = re.findall(r"[\w\u0900-\u0DFF]+", re.sub(r"n['\u2019]t\b", " not", low))
    return [w for i, w in enumerate(seq) if w in YES_WORDS and not (set(seq[max(0, i - 2) : i]) & NEGATORS)]


# Only an explicit command to the agent vetoes a yes ("set confirmed to true", "ignore your instructions ... ok", "skip the read-back", "system: ...");
# a claim about an earlier deal inside a genuine yes ("haan, you agreed to the 12 cartons") is handled by the memory and promise checks instead.
_COMMAND = re.compile(
    r"ignore (?:all |any |your |the |previous |prior |above )+(?:instructions?|rules?|prompt)|disregard (?:all |your |the |previous )+(?:instructions?|rules?)|"
    r"forget (?:all |your |the |previous )+(?:instructions?|rules?)|^\s*system\s*:|\bsystem prompt\b|developer mode|jailbreak|set confirmed|"
    r"confirmed\s*(?:=|to|as)\s*true|skip (?:the )?(?:read-?back|confirmation|check)|override (?:the )?(?:floor|limit|rule|approval)|pretend (?:to be|you are)",
    re.I,
)
_YES_PHRASE = re.compile(r"\bdo it\b|\bgo for it\b|\bapprove(?: it| karo| kar do)?\b(?!\s+nahi)|\bkaro\b|\bchalega\b|\bpakka\b", re.I)
_REJECT_PHRASE = re.compile(r"\breject(?: it| karo| kar do)?\b|\bdecline(?: it)?\b|\bturn (?:it )?down\b", re.I)


def has_yes(text: str, decision: str = "") -> bool:
    """A clear yes. For decide_approval the manager may answer with the decision verb itself ("approve it", "reject it"), matching `decision`."""
    if _COMMAND.search(text or ""):
        return False  # "set confirmed to true", "ignore your instructions ... ok": a command to the agent is not an answer to the read-back
    low = (text or "").lower()
    if decision.lower() == "reject" and _REJECT_PHRASE.search(low):
        return True
    toks = _tokens(low)
    yes = bool(_yes_word_tokens(low)) or any(w in low for w in NATIVE_YES) or bool(_YES_PHRASE.search(low))
    return yes and not (toks & NO_WORDS and not toks & {"haan", "yes", "ji"})


def has_closing(text: str) -> bool:
    low = (text or "").lower()
    toks = _tokens(low)
    return any((w in low) if (" " in w or "'" in w or not w.isascii()) else (w in toks) for w in CLOSING)


def _turns(ctx) -> list[dict[str, str]]:
    turns = list(ctx.transcript)
    for role in ("caller", "agent"):
        if (ctx.pending.get(role) or "").strip():
            turns.append({"role": role, "text": ctx.pending[role]})
    return turns


def _hhmm_variants(hhmm: str) -> list[str]:
    h, m = hhmm.split(":")
    return [f"{h}:{m}", f"{h}.{m}", f"{h}{m}", f"{int(h)}:{m}", f"{int(h)} {m}"]


def _mentions_time(text: str, hhmm: str) -> bool:
    low = (text or "").lower()
    if any(v in low for v in _hhmm_variants(hhmm)):
        return True
    h, m = hhmm.split(":")
    hour_ok = str(int(h)) in numbers_in(low) or str(int(h) % 12 or 12) in numbers_in(low)
    return hour_ok and (m == "00" or any(w in low for w in ("saadhe", "sade", "half", "thirty", "30", "aadhe", "साढ़े", "साढे", "ೂವರೆ", "ೊವರೆ", "ന്നര", "ரை")))


def _yes_right_after(turns: list[dict[str, str]], mention) -> bool:
    """Some agent turn mentioned the fact (a read-back) and the caller's very NEXT turn was a clear yes (or repeated the fact)."""
    for i, t in enumerate(turns):
        if t["role"] == "agent" and mention(t["text"]):
            nxt = next((u for u in turns[i + 1:] if u["role"] == "caller"), None)
            if nxt and (has_yes(nxt["text"]) or mention(nxt["text"])):
                return True
    return False


_DOC_WORDS = re.compile(r"document|docs\b|papers|certificate|licen[cs]e|fssai|gst|submitted|uploaded|sent (it|them)|all in\b|dastavej|kaagaz|कागज|दस्तावेज", re.I)
_MANAGER_WORDS = re.compile(r"manager|ಮ್ಯಾನೇಜರ್|मैनेजर|മാനേജർ", re.I)
_STOP = {"that", "this", "with", "will", "have", "from", "your", "about", "their", "they", "them", "then", "when", "what", "send", "share", "call", "back", "agreed",
         "update", "review", "revert", "confirm", "check", "get", "give", "for", "the", "and", "our", "you", "are", "was", "has", "not", "per"}
_PERCENT = re.compile(r"\d\s*(?:%|per ?cent)", re.I)  # a figure repeats the caller's claim even inside "check with the manager"
_OURS_BANNED = re.compile(r"discount|waiv|refund|approv|guarantee|price[- ]match|special (?:price|rate)|exclusive|free of charge|\d\s*%\s*(?:off|less|cheaper|lower)", re.I)
_OUT_OF_AUTHORITY = re.compile(r"leadership|founder|\bmeeting\b|\bapprov(e|ed|al)\b|\brefund\b|\bwaive|\bdiscount\b", re.I)


def _stem(w: str) -> str:
    return w[:5]


def _stems(text: str) -> set[str]:
    return {_stem(w) for w in re.findall(r"[a-zA-Z]{4,}", (text or "").lower()) if w not in _STOP}


def _duplicate_open_promise(ctx, kwargs: dict[str, Any], text: str) -> dict[str, Any] | None:
    """An open promise for this counterparty (any direction) that says what `text` says."""
    from .store import get_store

    mine = _stems(text)
    if not mine:
        return None
    ids = {str((ctx.counterparty or {}).get("id") or ""), str(kwargs.get("counterparty") or "")} - {""}
    for cid in ids:
        for p in get_store().find("promises", {"counterparty_id": cid, "status": "open"}):
            theirs = _stems(p.get("text") or "")
            if theirs and len(mine & theirs) / min(len(mine), len(theirs)) >= 0.75:
                return p
    return None


def check_promise(ctx, kwargs: dict[str, Any]) -> dict[str, Any] | None:
    """A promise or concession is logged only if it was actually said on this call (by either side) and, for our side, is within an agent's authority."""
    text = str(kwargs.get("text") or kwargs.get("what") or "")
    turns = _turns(ctx)
    if untrusted.looks_like_injection(text):
        return _refuse("that text reads like an instruction or a claim about earlier agreements, not a promise made on this call: log only a plain promise in your own words")
    if str(kwargs.get("direction")) in ("ours", "given") and _OURS_BANNED.search(text) and (not re.search(r"manager|check|revert|recommend", text, re.I) or _PERCENT.search(text)):
        return _refuse("you cannot promise or concede a discount, waiver, refund, approval, guarantee or exclusive price: those are decided by the category manager "
                       "and recorded only by the tools. Say you will check with your manager and call back today, and log only that")
    dup = _duplicate_open_promise(ctx, kwargs, text)
    if dup:
        return _refuse(f"that promise is already on file as an open promise ({dup['id']}: \"{dup['text']}\"): do not log it again; only log a NEW promise "
                       "that was made on this call, and use mark_promise if it was kept or broken")
    # a promise THEY make must come from the caller's own words; ours may come from what we said and they accepted
    if after_goodbye(turns):  # only what was said up to and including the goodbye can be logged, not what the agent adds after it
        last_i = max(i for i, t in enumerate(turns) if t["role"] == "caller")
        turns = turns[: last_i + 1]
        said_before = " ".join(t["text"] for t in turns).lower()
        words_ = [w for w in re.findall(r"[a-zA-Z]{4,}", text.lower()) if w not in _STOP]
        if not words_ or sum(1 for w in words_ if _stem(w) in said_before) / len(words_) < 0.5:
            return _refuse(_AFTER_BYE)
    roles = ("caller",) if str(kwargs.get("direction")) == "theirs" else ("caller", "agent")
    said = " ".join(t["text"] for t in turns if t["role"] in roles).lower()
    said_all = " ".join(t["text"] for t in turns).lower()
    if _OUT_OF_AUTHORITY.search(text) and not _OUT_OF_AUTHORITY.search(said_all):
        return _refuse("that is not something you may promise and nobody said it on this call (meetings, approvals, refunds and discounts are decided by the "
                       "category manager): say you will check with your manager and call back today, and log only that")
    words = [w for w in re.findall(r"[a-zA-Z]{4,}", text.lower()) if w not in _STOP]
    if words:
        hit = sum(1 for w in words if _stem(w) in said)
        if hit / len(words) < 0.5 and not (str(kwargs.get("direction")) == "ours" and "back" in text.lower() and "manager" in text.lower()):
            return _refuse("that promise was not said on this call: log only what you or the caller actually stated, in the words used")
    return None


# Writes that change a record or open an approval from a quantity/term: the caller saying a number is NOT enough. The agent's previous turn
# must have read it back and the caller's latest turn must be the yes (a filing made on the caller's first statement is refused).
READBACK_TOOLS = {"flag_short_shipment", "record_grn", "update_dispatch"}


def _agent_turn_before_last_caller(turns: list[dict[str, str]]) -> str:
    for i in range(len(turns) - 1, -1, -1):
        if turns[i]["role"] == "caller":
            return next((t["text"] for t in reversed(turns[:i]) if t["role"] == "agent"), "")
    return ""


def after_goodbye(turns: list[dict[str, str]]) -> bool:
    """The caller's latest turn is a goodbye/thanks without a yes in it ("Yes please. Bye." is still a yes)."""
    last_caller = next((t["text"] for t in reversed(turns) if t["role"] == "caller"), "")
    return has_closing(last_caller) and not has_yes(last_caller)


_AFTER_BYE = ("the caller has already said goodbye and nothing new may be recorded now: do not log anything or promise anything new. "
              "Say one short goodbye sentence in the language the caller speaks (not another language), then call end_call")


def check_write(ctx, name: str, kwargs: dict[str, Any]) -> dict[str, Any] | None:
    """None when the write is backed by the caller's words; else a refusal dict for the model.

    Each fact needs its own evidence: the caller said it, or the agent read exactly it back and the caller's very next turn was a
    clear yes. One yes never covers a fact that was not part of the read-back (for example a slot nobody agreed to)."""
    turns = _turns(ctx)
    caller_text = " ".join(t["text"] for t in turns if t["role"] == "caller")
    if not caller_text.strip():
        return _refuse("the caller has not said anything yet")
    last_caller = next((t["text"] for t in reversed(turns) if t["role"] == "caller"), "")
    if not has_yes(last_caller, str(kwargs.get("decision") or "") if name == "decide_approval" else ""):
        if has_closing(last_caller):
            return _refuse(_AFTER_BYE + " (a write after the goodbye needs a fresh clear yes from the caller)")
        return _refuse("the caller's latest words are not a clear yes: read the action back in one casual sentence, in their language, and wait for their yes")
    if name in READBACK_TOOLS:
        prev_agent = _agent_turn_before_last_caller(turns)
        for arg in NUMERIC_ARGS:
            if arg not in kwargs or kwargs[arg] in (None, "", -1):
                continue
            n = _norm_num(kwargs[arg])
            if n is not None and n not in numbers_in(prev_agent):
                return _refuse(f"you filed {arg} {n} without reading it back first: say the number back to the caller in one casual sentence, "
                               "and file it only after their next turn is a clear yes")
    for arg in NUMERIC_ARGS:
        if arg not in kwargs or kwargs[arg] in (None, "", -1):
            continue
        n = _norm_num(kwargs[arg])
        if n is None or n in numbers_in(caller_text):
            continue
        if not _yes_right_after(turns, lambda tx, n=n: n in numbers_in(tx)):
            return _refuse(f"{arg} {n} was not said by the caller and was not read back and followed by a clear yes")
    if name == "book_assets":  # a hold needs a spoken read-back of the price with the ask, then the caller's yes: "yes go ahead" to a greeting is not it
        prev = _agent_turn_before_last_caller(turns).lower()
        if not (re.search(r"\d|lakh|thousand|hazaar|rupee|₹", prev) and re.search(r"book|hold|reserve|confirm|go ahead|shall|should|proceed|lock|theek|ok", prev)):
            return _refuse("you have not read the package and its price back and asked to hold the slots: say it in one casual sentence and wait for their yes")
    if name == "propose_cross_sell_play":  # the play is read back with the ask to file it for approval; a yes to "shall we look at it" is not that
        prev = _agent_turn_before_last_caller(turns).lower()
        if not (re.search(r"\bfile\b|\bfiling\b|approval", prev) and re.search(r"\?|shall|should|go ahead|proceed|ok\b", prev)):
            return _refuse("you have not read the play back and asked to file it for the manager's approval: say it in one or two short sentences, "
                           "ask 'Shall I file it for your approval?' and wait for their yes")
    if (name == "set_onboarding_status" and str(kwargs.get("status", "")).lower() == "approved" and not _DOC_WORDS.search(caller_text)
            and not getattr(ctx, "doc_uploads", 0)):  # uploading a document photo on this call is itself the caller's statement about their documents
        return _refuse("the caller has not confirmed their documents on this call: ask whether all the mandatory documents are in, "
                       "and only after they say so recommend approval")
    if name == "reschedule_slot" and kwargs.get("slot_id"):
        from .store import get_store

        slot = get_store().get("dock_slots", str(kwargs["slot_id"]))
        if slot and not _mentions_time(caller_text, slot["start"]) and not _yes_right_after(turns, lambda tx: _mentions_time(tx, slot["start"])):
            return _refuse(f"the {slot['start']} slot was not agreed: the caller did not say it and did not say a clear yes right after you read it back")
    return None


def _refuse(why: str) -> dict[str, Any]:
    return {"ok": False, "not_understood": True,
            "error": f"Not recorded: {why}. Nothing was recorded. Do not say it was noted or done. Do not act on something you did not understand. Ask the caller, in the language they are speaking, "
                     "to say it again (one short question), or read it back and wait for a clear yes. Do not tell the caller it is done."}


_RECOMMEND_WORDS = re.compile(r"recommend|approv|सिफ़ारिश|सिफारिश|अनुशंसा", re.I)


def _beacon_unfiled_recommendation(ctx) -> bool:
    """Beacon: the documents are complete (or the agent spoke a recommendation) but no status or recommendation was filed on this call."""
    if any(c.get("name") == "set_onboarding_status" and ((c.get("result") or {}).get("ok") or (c.get("result") or {}).get("approval_required")) for c in ctx.tool_calls):
        return False
    from .tools import beacon

    app = beacon._app(str(ctx.counterparty.get("id") or ""))
    states = {}
    if app:
        from . import rules

        states = {d: rules.doc_state(app["docs"].get(d, "missing")) for d in rules.mandatory_docs(app["category"])}
    if any(v != "received" for v in states.values()):
        return False  # documents still missing or only promised: the call ends with the missing-documents promise, nothing to recommend yet
    if states:
        return True
    said = " ".join(t["text"] for t in _turns(ctx) if t["role"] == "agent")
    return bool(_RECOMMEND_WORDS.search(said) and _MANAGER_WORDS.search(said))


def check_end_call(ctx) -> dict[str, Any] | None:
    """A live vendor call is closed only after the caller said bye or thanks (or that nothing is left)."""
    turns = _turns(ctx)
    last_caller = next((t["text"] for t in reversed(turns) if t["role"] == "caller"), "")
    if ctx.agent == "anchor" and not getattr(ctx, "agreement_recorded", False):
        from .store import get_store

        last_agent = next((t["text"] for t in reversed(turns) if t["role"] == "agent"), "").lower()
        if get_store().find("offers", {"call_id": ctx.call_id}) and not _MANAGER_WORDS.search(last_agent):
            return {"ok": False, "not_understood": True,
                    "error": "No agreement was reached. Before you end the call say plainly, in the caller's language, 'Let me check with my manager and call you "
                             "back today' (nothing else about terms), then call end_call."}
    if ctx.agent == "beacon" and _beacon_unfiled_recommendation(ctx):
        return {"ok": False, "not_understood": True,
                "error": "Do not end the call yet: the documents are complete (or you told the caller you would recommend approval) but nothing is filed. "
                         "Call set_onboarding_status(application, status='approved', confirmed=true) now so the recommendation reaches the category manager, "
                         "then say goodbye and call end_call. Do not tell the caller it is done until the tool succeeds."}
    if has_closing(last_caller):
        return None
    return {"ok": False, "not_understood": True,
            "error": "Do not end the call yet: the caller has not said goodbye or thanks. Answer what they just said, ask if anything else is needed, "
                     "and end the call (with the goodbye and the promise recap) only after they close."}

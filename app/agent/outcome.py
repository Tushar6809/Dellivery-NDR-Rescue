from datetime import date, datetime, timedelta
import re
from zoneinfo import ZoneInfo

from app.agent.playbooks import say
from app.agent.llm import classify
from app.safety.guard import OFFERS
from app.safety.optout import stop

YES = re.compile(
    r"^(yes|y|ok(?:ay)?|confirm(?:ed)?|correct|sure|haan?|theek|sahi|हाँ|हां|जी|ठीक|ஆம்|சரி)(?:[\s,.!।]+(?:yes|correct|please|confirm|sahi hai|sahi|hai|kar do|सही है|சரி))?[\s,.!।]*$",
    re.I,
)
REFUSE = re.compile(
    r"never ordered|didn.?t order|cancel|return it|don.?t want|nahi chahiye|wapas|order.*nahi|वापस|रद्द|नहीं चाहिए|ऑर्डर नहीं|ரத்து|வேண்டாம்|செய்யவில்லை",
    re.I,
)
ABUSE = re.compile(
    r"idiot|go to hell|fuck|useless|pagal|bekaar|बेकार|परेशान मत|பயனற்ற|தொல்லை|leave me alone|don't contact",
    re.I,
)
SLOTS = {
    "morning": "morning|subah|सुबह|காலை",
    "afternoon": "afternoon|dopahar|दोपहर|மதியம்",
    "evening": "evening|shaam|sham|शाम|மாலை",
}
DAYS = {
    2: "day after tomorrow|parso|परसों|நாளை மறுநாள்",
    1: "tomorrow|kal|कल|நாளை",
    0: "today|aaj|आज|இன்று",
    3: "in 3 days|three days|teen din|तीन दिन|மூன்று நாட்",
}
ADDRESS = ("address_update", "redirect")


def today():
    return datetime.now(ZoneInfo("Asia/Kolkata")).date()


def valid(day, now):
    return now <= day <= now + timedelta(days=3) and day.weekday() != 6


def location(text, prior, original):
    fields = dict(prior)
    pin = re.search(r"(?<!\d)\d{5,7}(?!\d)", text)
    if pin:
        fields["pincode"] = pin[0]
        text = text[: pin.start()]
    text = re.sub(
        r"(?i)(?:pincode|pin code|pin|पिनकोड|பின்கோடு)\s*[:\-]?\s*$", "", text
    ).strip(" ,")
    text = re.sub(r"^.*?[।.]\s*(?:It is )?", "", text, flags=re.I)
    parts = [x.strip() for x in text.split(",") if x.strip()]
    if parts and (
        len(parts) > 1
        and pin
        or re.search("near |landmark|ke paas|के पास|அருகில்", text, re.I)
    ):
        mark = re.sub(
            r"^(?:near |landmark[: ]+)|\s*(?:ke paas|के पास|அருகில்)$",
            "",
            parts.pop(),
            flags=re.I,
        )
        if mark:
            fields["landmark"] = mark.strip()
    if parts and re.search(r"\d", parts[0]):
        fields["line1"] = ", ".join(parts)
    fields.setdefault("city", original.get("city"))
    if fields.get("landmark") and not fields.get("line1") and original.get("line1"):
        for k in ("line1", "pincode"):
            fields.setdefault(k, original.get(k))
    return fields


def decide(text, lang, reason, state, original, serviceable, now=None, use_model=True):
    """Return (action to commit, next state, reply). Pending actions never write."""
    now = now or today()
    t = text.strip().lower()
    pending = state.get("pending")
    fields = state.get("fields", {}).copy()
    if stop(t):
        return "opt_out", {}, ""
    if ABUSE.search(t):
        return "close_politely", {}, say("close_politely", lang)
    if OFFERS.search(t):
        return "no_promise", {}, say("no_promise", lang)
    if pending and (YES.fullmatch(t) or (pending == "rto" and REFUSE.search(t))):
        if pending == "reattempt" and not valid(
            date.fromisoformat(fields["date"]), now
        ):
            return None, {}, say("FUTURE_DELIVERY_REQUESTED", lang)
        if pending in ADDRESS and not serviceable(fields["pincode"]):
            fields.pop("pincode")
            return None, {"fields": fields, "kind": pending}, say("pin", lang)
        return pending, state, say("done", lang)
    if t in {"no", "nahi", "नहीं", "இல்லை"}:
        return None, {}, say("FUTURE_DELIVERY_REQUESTED", lang)
    if REFUSE.search(t):
        return None, {"pending": "rto"}, say("CUSTOMER_REFUSED", lang)
    if re.search("prepaid|online|upi|ऑनलाइन|ஆன்லை", t) and not re.search(
        "don.t|not |nahi|नहीं|வேண்டாம்", re.split("[.।]", t)[-1]
    ):
        return None, {"pending": "prepaid"}, say("COD_NOT_READY", lang)
    if re.search("cricket|score|match|recommend|phone batao|मैच|மேட்ச்", t):
        return None, {"topic": "redirect"}, say(reason, lang)
    slot = next((k for k, v in SLOTS.items() if re.search(v, t)), None)
    offset = next((k for k, v in DAYS.items() if re.search(v, t)), None)
    iso = re.search(r"\d{4}-\d\d-\d\d", t)
    if slot or offset is not None or iso:
        if state.get("kind") != "reattempt":
            fields = {}
        if slot:
            fields["slot"] = slot
        if iso or offset is not None:
            try:
                day = (
                    date.fromisoformat(iso[0]) if iso else now + timedelta(days=offset)
                )
                if not valid(day, now):
                    raise ValueError
                fields["date"] = day.isoformat()
            except ValueError:
                fields.pop("date", None)
        draft = {"kind": "reattempt", "fields": fields}
        if fields.get("date") and fields.get("slot"):
            draft["pending"] = "reattempt"
            return (
                None,
                draft,
                f'{say("confirm", lang)} — {fields["date"]}, {say(fields["slot"], lang)}?',
            )
        return None, draft, say("FUTURE_DELIVERY_REQUESTED", lang)
    if (
        re.search(
            r"\d{5}|address|landmark|near |ke paas|पता|के पास|முகவரி|அருகில்|flat |house |redirect",
            t,
        )
        or state.get("kind") in ADDRESS
        or (reason == "ADDRESS_ISSUE" and re.search(r"\d", t))
    ):
        kind = state.get("kind") if state.get("kind") in ADDRESS else "address_update"
        if re.search("redirect|instead|different location|elsewhere|deliver to", t) or (
            not re.search(r"\d{5}", t)
            and re.search("landmark|near |ke paas|के पास|அருகில்", t)
            and not fields.get("line1")
        ):
            kind = "redirect"
        fields = location(
            text, fields if state.get("kind") in ADDRESS else {}, original
        )
        draft = {"kind": kind, "fields": fields}
        pin = fields.get("pincode")
        if pin and (not re.fullmatch(r"[1-9]\d{5}", pin) or not serviceable(pin)):
            fields.pop("pincode")
            return None, draft, say("pin", lang)
        if all(fields.get(k) for k in ("line1", "landmark", "city", "pincode")):
            draft["pending"] = kind
            detail = ", ".join(
                fields[k] for k in ("line1", "landmark", "city", "pincode")
            )
            return None, draft, f'{say("confirm", lang)} — {detail}?'
        return None, draft, say("ADDRESS_ISSUE", lang)
    topic = classify(t) if use_model else None
    if topic in ("prepaid", "rto"):
        return (
            None,
            {"pending": topic},
            say("COD_NOT_READY" if topic == "prepaid" else "CUSTOMER_REFUSED", lang),
        )
    return (
        None,
        {"topic": "redirect"},
        say("FUTURE_DELIVERY_REQUESTED" if topic else reason, lang),
    )

from datetime import date
from threading import RLock
from uuid import uuid4

from sqlmodel import select

from app.agent.language import detect, LANGS
from app.agent.outcome import decide, ADDRESS
from app.agent.playbooks import say
from app.models import (
    Conversation,
    NDREvent,
    Message,
    Shipment,
    Brand,
    OptOut,
    TimelineEvent,
    utc_now,
)
from app.outcomes import apply_outcome
from app.safety.guard import guard
from app.safety.optout import stop, suppress
from app.timeline import append
from app.tms.client import TMSClient, TMSError
from data.seed import DEMO_PREFIX, brand_for

locks = [RLock() for _ in range(128)]
LOCAL = {"no_reply", "no_promise", "close_politely"}


def lock_for(key):
    return locks[hash(key) % len(locks)]


def is_taken_over(session, conversation_id):
    conv = session.get(Conversation, conversation_id)
    return bool(conv and conv.human_takeover)


def audit(s, c, kind, data=None, actor="agent"):
    append(s, c.awb, kind, actor, kind.replace("_", " ").title(), data or {}, c.id)


def send(s, c, text, inbound=False):
    if not inbound:
        if s.get(OptOut, s.get(Shipment, c.awb).phone):
            return []
        text = guard(text, say("no_promise", c.language))
    c.turn_count += 1
    c.last_message_at = utc_now()
    actor = "customer" if inbound else "agent"
    s.add(
        Message(
            conversation_id=c.id,
            seq=c.turn_count,
            direction="in" if inbound else "out",
            sender=actor,
            text=text,
            language=c.language,
        )
    )
    audit(
        s, c, "MESSAGE_IN" if inbound else "MESSAGE_OUT", {"seq": c.turn_count}, actor
    )
    return [text]


def start(s, event, tenant):
    awb = event["awb"]
    with lock_for(awb):
        eid = tenant + ":" + str(event.get("ndr_id") or event.get("id") or awb)
        ndr = s.exec(select(NDREvent).where(NDREvent.tms_event_id == eid)).first()
        if ndr:
            c = s.exec(
                select(Conversation).where(Conversation.ndr_event_id == ndr.id)
            ).first()
            if c:
                return c.id, []
        customer = event.get("customer") or {}
        address = event.get("address") or {}
        brand = brand_for(s, event.get("brand") or "Unknown")
        phone = customer.get("phone") or event.get("phone") or eid
        shipment = s.get(Shipment, awb)
        if not shipment:
            shipment = Shipment(
                awb=awb,
                brand_id=brand.id,
                customer_name=customer.get("name", ""),
                phone=phone,
                address_line=address.get("line1", ""),
                landmark=address.get("landmark"),
                city=address.get("city", ""),
                state=address.get("state", ""),
                pincode=address.get("pincode", ""),
                payment_mode=event.get("payment_mode", "COD"),
                order_value_inr=event.get("cod_amount") or 0,
            )
            s.add(shipment)
            s.flush()
        elif shipment.phone != phone or shipment.brand_id != brand.id:
            raise TMSError(409)
        reason = event.get("reason_code") or "CUSTOMER_NOT_REACHABLE"
        if reason not in {
            "CUSTOMER_NOT_REACHABLE",
            "ADDRESS_ISSUE",
            "FUTURE_DELIVERY_REQUESTED",
            "CUSTOMER_REFUSED",
            "COD_NOT_READY",
        }:
            reason = "CUSTOMER_NOT_REACHABLE"
        if not ndr:
            ndr = NDREvent(
                tms_event_id=eid,
                awb=awb,
                failure_reason=reason,
                attempt_no=event.get("attempt_no", 1),
                state="OPEN",
            )
            s.add(ndr)
            s.flush()
        lang = customer.get("preferred_language") or event.get("language") or "hi-Latn"
        lang = {
            "hinglish": "hi-Latn",
            "hindi": "hi",
            "tamil": "ta",
            "english": "en",
        }.get(lang, lang)
        if lang not in LANGS or lang not in brand.languages:
            lang = next((x for x in LANGS if x in brand.languages), "en")
        c = Conversation(
            id=uuid4().hex,
            awb=awb,
            ndr_event_id=ndr.id,
            brand_id=brand.id,
            language=lang,
        )
        s.add(c)
        s.flush()
        if s.get(OptOut, phone):
            c.state = ndr.state = "CLOSED"
            audit(s, c, "SUPPRESSED")
            return c.id, []
        pending = {"CUSTOMER_REFUSED": "rto", "COD_NOT_READY": "prepaid"}.get(reason)
        audit(s, c, "DRAFT", {"pending": pending})
        prefix = say("hello", lang) + " " if brand.tone.startswith("warm") else ""
        replies = send(s, c, prefix + say(reason, lang))
        return c.id, replies


def finish(s, c, action, fields, client, *, actor="agent", evidence=""):
    if c.awb.startswith(DEMO_PREFIX):
        raise TMSError(403)
    reconciled = False

    def writer(kind, payload, key):
        nonlocal reconciled
        if kind in LOCAL:
            return 200, {"local_only": True}
        status, body = client.writer(kind, payload, key)
        reconciled = body.get("reconciled", False)
        return status, body

    result = apply_outcome(
        s,
        conversation_id=c.id,
        outcome_type=action,
        actor=actor,
        evidence=evidence,
        new_slot_date=(
            date.fromisoformat(fields["date"]) if fields.get("date") else None
        ),
        new_slot_window=fields.get("slot"),
        address_line=fields.get("line1"),
        landmark=fields.get("landmark"),
        city=fields.get("city"),
        pincode=fields.get("pincode"),
        pincode_serviceable=True if action in ADDRESS else None,
        writer=writer,
    )
    if not result.ok:
        raise TMSError()
    if reconciled:
        audit(s, c, "TMS_WRITE_RECONCILED", {"action": action}, actor)
    if action in LOCAL and result.outcome:
        result.outcome.tms_written = False
        audit(s, c, "LOCAL_ONLY", {"action": action})
    if action == "redirect":
        audit(s, c, "OPEN_MAPPING", {"route": "address"})
    return result


def handle_inbound(session, conversation_id, text, client=None):
    s = session
    with lock_for(conversation_id):
        c = s.get(Conversation, conversation_id, populate_existing=True)
        if not c or c.awb.startswith(DEMO_PREFIX):
            return []
        ship = s.get(Shipment, c.awb)
        if s.get(OptOut, ship.phone):
            return []
        ndr = s.get(NDREvent, c.ndr_event_id)
        if stop(text):
            suppress(s, ship.phone, c.id)
            if c.state == "RESOLVED":
                # A previous outcome is immutable. Use a separate consent event.
                consent = NDREvent(
                    tms_event_id="stop:" + c.id, awb=c.awb, failure_reason="STOP"
                )
                s.add(consent)
                s.flush()
                c = Conversation(
                    id=uuid4().hex,
                    awb=c.awb,
                    brand_id=c.brand_id,
                    ndr_event_id=consent.id,
                    language=c.language,
                )
                s.add(c)
                s.commit()
            audit(s, c, "OPT_OUT")
            finish(s, c, "opt_out", {}, client or TMSClient())
            return []
        if c.human_takeover and not c.closed_at:
            send(s, c, text, True)
            return []
        if c.state != "OPEN" or c.human_takeover:
            return []
        client = client or TMSClient()
        brand = s.get(Brand, c.brand_id)
        lang = detect(text, c.language)
        if lang in brand.languages:
            c.language = lang
        send(s, c, text, True)
        last = s.exec(
            select(TimelineEvent)
            .where(TimelineEvent.conversation_id == c.id, TimelineEvent.type == "DRAFT")
            .order_by(TimelineEvent.id.desc())
        ).first()
        original = dict(line1=ship.address_line, city=ship.city, pincode=ship.pincode)
        action, state, reply = decide(
            text,
            c.language,
            ndr.failure_reason,
            last.payload if last else {},
            original,
            client.serviceable,
        )
        allowed = set(brand.allowed_actions)
        if "reschedule" in allowed:
            allowed.add("reattempt")
        if "address_fix" in allowed:
            allowed.add("address_update")
        if action and action not in LOCAL and action not in allowed:
            c.state = ndr.state = "ESCALATED"
            audit(s, c, "BRAND_REVIEW")
            return send(s, c, say("human", c.language))
        audit(s, c, "DRAFT", state)
        if action:
            finish(s, c, action, state.get("fields", {}), client)
        return send(s, c, reply)

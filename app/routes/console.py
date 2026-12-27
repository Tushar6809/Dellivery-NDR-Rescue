from datetime import date, datetime, timezone
import hmac
from typing import Optional
from urllib.parse import quote_plus

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import func
from sqlmodel import Session, select

from app.config import settings
from app.deps import (
    SESSION_COOKIE_NAME,
    create_session_token,
    get_console_user,
    get_db,
    templates,
)
from app.metrics import compute_metrics
from app.models import (
    Brand,
    Conversation,
    Message,
    NDREvent,
    Outcome,
    Shipment,
    TimelineEvent,
)
from app.agent.orchestrator import finish, lock_for
from app.agent.outcome import today, valid
from app.routes.eval_api import client_for
from app.tms.client import TMSError
from data.seed import DEMO_PREFIX
from app.timeline import append as append_timeline

router = APIRouter()

STATE_PRIORITY = {
    "ESCALATED": 0,
    "NEW": 1,
    "IN_PROGRESS": 2,
    "UNRESOLVED": 3,
    "RESOLVED": 4,
}


def _format_age(dt: datetime) -> str:
    now = datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    seconds = max(0, int((now - dt).total_seconds()))
    if seconds < 60:
        return f"{seconds}s"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes}m"
    hours = minutes // 60
    if hours < 24:
        return f"{hours}h"
    return f"{hours // 24}d"


def _query_queue(
    session: Session,
    *,
    state: str = "",
    reason: str = "",
    language: str = "",
    brand: str = "",
    q: str = "",
) -> tuple[list[dict], dict, list[Brand], list[str]]:
    events = session.exec(select(NDREvent)).all()
    shipments = {s.awb: s for s in session.exec(select(Shipment)).all()}
    brands = session.exec(select(Brand)).all()
    brand_map = {b.id: b.name for b in brands}
    convs = {c.ndr_event_id: c for c in session.exec(select(Conversation)).all()}

    last_msgs: dict[str, str] = {}
    for msg in session.exec(select(Message).order_by(Message.seq)).all():
        last_msgs[msg.conversation_id] = msg.text

    live = [e for e in events if not e.awb.startswith(DEMO_PREFIX)]
    counts = {
        "total": len(live),
        "escalated": sum(1 for e in live if e.state == "ESCALATED"),
        "in_progress": sum(1 for e in live if e.state in ("NEW", "IN_PROGRESS")),
        "resolved": sum(1 for e in live if e.state == "RESOLVED"),
    }
    reasons = sorted({e.failure_reason for e in events})

    q_lower = q.strip().lower()
    rows: list[dict] = []
    for ev in events:
        ship = shipments.get(ev.awb)
        conv = convs.get(ev.id)
        lang = conv.language if conv else ""
        b_id = ship.brand_id if ship else (conv.brand_id if conv else "")
        phone = ship.phone if ship else ""

        if state and ev.state != state:
            continue
        if reason and ev.failure_reason != reason:
            continue
        if language and lang != language:
            continue
        if brand and b_id != brand:
            continue
        if q_lower and q_lower not in ev.awb.lower() and q_lower not in phone.lower():
            continue

        rows.append(
            {
                "ndr_event_id": ev.id,
                "awb": ev.awb,
                "brand_id": b_id,
                "brand_name": brand_map.get(b_id, b_id),
                "phone": phone,
                "state": ev.state,
                "failure_reason": ev.failure_reason,
                "language": lang,
                "age": _format_age(ev.occurred_at),
                "occurred_at": ev.occurred_at.isoformat(),
                "conversation_id": conv.id if conv else None,
                "human_takeover": conv.human_takeover if conv else False,
                "last_message": last_msgs.get(conv.id, "") if conv else "",
            }
        )

    rows.sort(key=lambda r: (STATE_PRIORITY.get(r["state"], 9), r["occurred_at"]))
    return rows, counts, brands, reasons


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={"user": None, "error": None},
    )


@router.post("/login")
def login_submit(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
):
    valid_user = hmac.compare_digest(username, settings.console_user)
    expected = settings.console_password
    valid_pass = bool(expected) and hmac.compare_digest(password.encode(), expected.encode())
    if not (valid_user and valid_pass):
        return templates.TemplateResponse(
            request=request,
            name="login.html",
            context={"user": None, "error": "Invalid username or password."},
            status_code=401,
        )

    resp = RedirectResponse(url="/console", status_code=303)
    resp.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=create_session_token(username),
        httponly=True,
        samesite="lax",
        max_age=60 * 60 * 24 * 7,
    )
    return resp


@router.post("/logout")
def logout():
    resp = RedirectResponse(url="/login", status_code=303)
    resp.delete_cookie(SESSION_COOKIE_NAME)
    return resp


@router.get("/console", response_class=HTMLResponse)
def console_queue(
    request: Request,
    state: str = "",
    reason: str = "",
    language: str = "",
    brand: str = "",
    q: str = "",
    user: str = Depends(get_console_user),
    session: Session = Depends(get_db),
):
    rows, counts, brands, reasons = _query_queue(
        session, state=state, reason=reason, language=language, brand=brand, q=q
    )
    return templates.TemplateResponse(
        request=request,
        name="queue.html",
        context={
            "user": user,
            "rows": rows,
            "counts": counts,
            "brands": brands,
            "reasons": reasons,
            "filters": {
                "state": state,
                "reason": reason,
                "language": language,
                "brand": brand,
                "q": q,
            },
        },
    )


@router.get("/console/queue-rows", response_class=HTMLResponse)
def console_queue_rows(
    request: Request,
    state: str = "",
    reason: str = "",
    language: str = "",
    brand: str = "",
    q: str = "",
    user: str = Depends(get_console_user),
    session: Session = Depends(get_db),
):
    rows, _, _, _ = _query_queue(
        session, state=state, reason=reason, language=language, brand=brand, q=q
    )
    return templates.TemplateResponse(
        request=request,
        name="_queue_rows.html",
        context={"rows": rows},
    )


@router.get("/api/console/queue.json")
def console_queue_json(
    state: str = "",
    reason: str = "",
    language: str = "",
    brand: str = "",
    q: str = "",
    user: str = Depends(get_console_user),
    session: Session = Depends(get_db),
) -> dict:
    rows, counts, _, _ = _query_queue(
        session, state=state, reason=reason, language=language, brand=brand, q=q
    )
    return {"counts": counts, "items": rows}


@router.get("/console/conversations/{conversation_id}", response_class=HTMLResponse)
def conversation_view(
    request: Request,
    conversation_id: str,
    notice: str = "",
    user: str = Depends(get_console_user),
    session: Session = Depends(get_db),
):
    conv = session.get(Conversation, conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")

    brand = session.get(Brand, conv.brand_id)
    ndr = session.get(NDREvent, conv.ndr_event_id)
    messages = session.exec(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.seq)
    ).all()
    outcome = session.exec(
        select(Outcome).where(Outcome.conversation_id == conversation_id)
    ).first()
    timeline = session.exec(
        select(TimelineEvent)
        .where(TimelineEvent.awb == conv.awb)
        .order_by(TimelineEvent.seq)
    ).all()

    return templates.TemplateResponse(
        request=request,
        name="conversation.html",
        context={
            "user": user,
            "conv": conv,
            "brand": brand,
            "ndr": ndr,
            "messages": messages,
            "outcome": outcome,
            "timeline": timeline,
            "notice": notice,
        },
    )


@router.post("/console/conversations/{conversation_id}/message")
def conversation_send_message(
    conversation_id: str,
    text: str = Form(...),
    user: str = Depends(get_console_user),
    session: Session = Depends(get_db),
):
    conv = session.get(Conversation, conversation_id)
    if conv and conv.awb.startswith(DEMO_PREFIX):
        raise HTTPException(403, "Demo conversations are read-only")
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")

    clean_text = text.strip()
    if clean_text:
        max_seq = session.exec(
            select(func.max(Message.seq)).where(Message.conversation_id == conversation_id)
        ).one()
        msg = Message(
            conversation_id=conversation_id,
            seq=(max_seq or 0) + 1,
            direction="out",
            sender="human",
            text=clean_text,
            language=conv.language,
        )
        conv.last_message_at = datetime.now(timezone.utc)
        session.add(msg)
        session.add(conv)
        append_timeline(
            session,
            awb=conv.awb,
            event_type="MESSAGE_OUT",
            actor=f"human:{user}",
            summary=f"Ops message sent: {clean_text[:80]}",
            payload={"sender": "human", "text": clean_text},
            conversation_id=conversation_id,
            commit=False,
        )
        session.commit()

    return RedirectResponse(url=f"/console/conversations/{conversation_id}", status_code=303)


@router.post("/console/conversations/{conversation_id}/takeover")
def conversation_takeover(
    conversation_id: str,
    user: str = Depends(get_console_user),
    session: Session = Depends(get_db),
):
    conv = session.get(Conversation, conversation_id)
    if conv and conv.awb.startswith(DEMO_PREFIX):
        raise HTTPException(403, "Demo conversations are read-only")
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")

    if not conv.human_takeover:
        conv.human_takeover = True
        conv.human_user = user
        session.add(conv)
        append_timeline(
            session,
            awb=conv.awb,
            event_type="TAKEOVER",
            actor=f"human:{user}",
            summary=f"Human takeover enabled by {user}",
            payload={"human_user": user},
            conversation_id=conversation_id,
            commit=False,
        )
        session.commit()

    return RedirectResponse(url=f"/console/conversations/{conversation_id}", status_code=303)


@router.post("/console/conversations/{conversation_id}/release")
def conversation_release(
    conversation_id: str,
    user: str = Depends(get_console_user),
    session: Session = Depends(get_db),
):
    conv = session.get(Conversation, conversation_id)
    if conv and conv.awb.startswith(DEMO_PREFIX):
        raise HTTPException(403, "Demo conversations are read-only")
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")

    if conv.human_takeover:
        conv.human_takeover = False
        conv.human_user = None
        session.add(conv)
        append_timeline(
            session,
            awb=conv.awb,
            event_type="RELEASE",
            actor=f"human:{user}",
            summary=f"Conversation released back to agent by {user}",
            payload={"human_user": user},
            conversation_id=conversation_id,
            commit=False,
        )
        session.commit()

    return RedirectResponse(url=f"/console/conversations/{conversation_id}", status_code=303)


@router.post("/console/conversations/{conversation_id}/action")
def conversation_manual_action(
    conversation_id: str,
    outcome_type: str = Form(...),
    new_slot_date: str = Form(""),
    new_slot_window: str = Form(""),
    address_line: str = Form(""),
    landmark: str = Form(""),
    pincode: str = Form(""),
    evidence: str = Form(""),
    user: str = Depends(get_console_user),
    session: Session = Depends(get_db),
):
    conv = session.get(Conversation, conversation_id)
    if conv and conv.awb.startswith(DEMO_PREFIX):
        raise HTTPException(403, "Demo conversations are read-only")
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")

    action = {
        "NEW_SLOT": "reattempt", "ADDRESS_FIX": "address_update",
        "PREPAID_SWITCH": "prepaid", "REFUSED": "rto", "NOT_ORDERED": "rto",
        "ESCALATE_HUMAN": "escalate",
    }.get(outcome_type)
    if not action:
        raise HTTPException(422, "Unknown action")

    def notice(message):
        return RedirectResponse(
            url=f"/console/conversations/{conversation_id}?notice={quote_plus(message)}",
            status_code=303,
        )

    with lock_for(conversation_id):
        session.refresh(conv)
        if conv.state == "RESOLVED":
            return notice("Already resolved")
        event = session.get(NDREvent, conv.ndr_event_id)
        actor = f"human:{user}"
        if action == "escalate":
            conv.state = event.state = "ESCALATED"
            append_timeline(session, conv.awb, "HUMAN_ACTION", actor,
                            "Escalated for review", conversation_id=conv.id)
            return notice("Escalated")

        client = client_for(conv.id, event)
        fields = {}
        if action == "reattempt":
            try:
                day = date.fromisoformat(new_slot_date.strip())
            except ValueError:
                return notice("Invalid date format")
            if not valid(day, today()) or new_slot_window not in ("morning", "afternoon", "evening"):
                return notice("Choose a valid delivery day and slot")
            fields = {"date": day.isoformat(), "slot": new_slot_window}
        elif action == "address_update":
            pin = pincode.strip()
            fields = dict(line1=address_line.strip(), landmark=landmark.strip(),
                          city=session.get(Shipment, conv.awb).city, pincode=pin)
            if not all(fields.values()) or len(pin) != 6 or not pin.isascii() or not pin.isdigit():
                return notice("Complete the address and six-digit PIN")
            try:
                if not client.serviceable(pin):
                    return notice("PIN is not serviceable")
            except TMSError:
                return notice("PIN lookup failed. No address change sent.")
        try:
            result = finish(session, conv, action, fields, client,
                            actor=actor, evidence=evidence.strip())
        except TMSError:
            return notice("TMS update not confirmed. Review the timeline.")
        return notice(result.message)


@router.get("/console/metrics", response_class=HTMLResponse)
def console_metrics(
    request: Request,
    user: str = Depends(get_console_user),
    session: Session = Depends(get_db),
):
    metrics = compute_metrics(session)
    return templates.TemplateResponse(
        request=request,
        name="metrics.html",
        context={"user": user, "metrics": metrics},
    )


@router.get("/console/shipments/{awb}", response_class=HTMLResponse)
def shipment_timeline_view(
    request: Request,
    awb: str,
    user: str = Depends(get_console_user),
    session: Session = Depends(get_db),
):
    shipment = session.get(Shipment, awb)
    if not shipment:
        raise HTTPException(status_code=404, detail="Shipment not found")

    brand = session.get(Brand, shipment.brand_id)
    timeline = session.exec(
        select(TimelineEvent)
        .where(TimelineEvent.awb == awb)
        .order_by(TimelineEvent.seq)
    ).all()

    return templates.TemplateResponse(
        request=request,
        name="shipment.html",
        context={
            "user": user,
            "shipment": shipment,
            "brand": brand,
            "timeline": timeline,
        },
    )

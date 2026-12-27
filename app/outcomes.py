from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any, Callable, Optional

from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app.idempotency import (
    IdempotencyConflictError,
    get_or_create,
    mark_failed,
    mark_succeeded,
)
from app.models import Conversation, NDREvent, Outcome
from app.timeline import append as append_timeline


@dataclass
class ApplyOutcomeResult:
    ok: bool
    already_resolved: bool
    message: str
    outcome: Optional[Outcome] = None


def apply_outcome(
    session: Session,
    *,
    conversation_id: str,
    outcome_type: str,
    actor: str,
    evidence: str = "",
    confidence: float = 1.0,
    new_slot_date: Optional[date] = None,
    new_slot_window: Optional[str] = None,
    address_line: Optional[str] = None,
    landmark: Optional[str] = None,
    pincode: Optional[str] = None,
    city: Optional[str] = None,
    pincode_serviceable: Optional[bool] = None,
    prepaid_link_sent: Optional[bool] = None,
    raw_model_json: Optional[dict[str, Any]] = None,
    writer: Callable[[str, dict[str, Any], str], tuple[int, dict[str, Any]]],
) -> ApplyOutcomeResult:
    """
    Single idempotent write path for both the agent and manual console actions.

    Enforces:
    1. Conversation not already RESOLVED & unique Outcome per conversation.
    2. Deterministic idempotency key in idempotency_keys.
    3. TMS_WRITE_ATTEMPTED before the write, TMS_WRITE_SUCCEEDED/FAILED after.
    """
    conv = session.get(Conversation, conversation_id)
    if not conv:
        raise ValueError(f"Conversation {conversation_id} not found")

    existing_outcome = session.exec(
        select(Outcome).where(Outcome.conversation_id == conversation_id)
    ).first()
    # A reminder timeout is a handoff, not the operator's final decision.
    handoff = (
        actor.startswith("human:")
        and existing_outcome is not None
        and existing_outcome.outcome_type == "no_reply"
        and not existing_outcome.tms_written
    )
    if conv.state == "RESOLVED" or (existing_outcome is not None and not handoff):
        return ApplyOutcomeResult(
            ok=True,
            already_resolved=True,
            message="Already resolved",
            outcome=existing_outcome,
        )

    ndr = session.get(NDREvent, conv.ndr_event_id)
    key = f"{outcome_type.lower()}:{conv.awb}:{conv.ndr_event_id}"
    payload: dict[str, Any] = {
        "awb": conv.awb,
        "ndr_event_id": conv.ndr_event_id,
        "outcome_type": outcome_type,
        "new_slot_date": new_slot_date.isoformat() if new_slot_date else None,
        "new_slot_window": new_slot_window,
        "address_line": address_line,
        "landmark": landmark,
        "pincode": pincode,
        "city": city,
    }

    eng = session.get_bind()
    try:
        idem = get_or_create(
            key,
            operation=f"tms.{outcome_type.lower()}",
            awb=conv.awb,
            body=payload,
            target_engine=eng,
        )
    except IdempotencyConflictError as exc:
        return ApplyOutcomeResult(ok=False, already_resolved=False, message=str(exc))

    if idem.is_replay and idem.state == "SUCCEEDED":
        return ApplyOutcomeResult(
            ok=True,
            already_resolved=True,
            message="Already resolved (idempotent replay)",
            outcome=existing_outcome,
        )

    append_timeline(
        session,
        awb=conv.awb,
        event_type="TMS_WRITE_ATTEMPTED",
        actor=actor,
        summary=f"Attempting {outcome_type} write for {conv.awb}",
        payload={"idempotency_key": key, "request": payload},
        conversation_id=conversation_id,
    )

    status_code, resp_body = writer(outcome_type, payload, key)

    if 200 <= status_code < 300:
        mark_succeeded(key, status_code, resp_body, target_engine=eng)
        values = dict(
            conversation_id=conversation_id,
            outcome_type=outcome_type,
            new_slot_date=new_slot_date,
            new_slot_window=new_slot_window,
            address_line=address_line,
            landmark=landmark,
            pincode=pincode,
            city=city,
            pincode_serviceable=pincode_serviceable,
            prepaid_link_sent=prepaid_link_sent,
            confidence=confidence,
            evidence=evidence or f"Resolved by {actor}",
            raw_model_json=raw_model_json or payload,
            tms_written=True,
        )
        if handoff:
            outcome = existing_outcome
            for field, value in values.items():
                setattr(outcome, field, value)
        else:
            outcome = Outcome(**values)
        session.add(outcome)
        try:
            session.flush()
        except IntegrityError:
            session.rollback()
            existing = session.exec(
                select(Outcome).where(Outcome.conversation_id == conversation_id)
            ).first()
            return ApplyOutcomeResult(
                ok=True,
                already_resolved=True,
                message="Already resolved",
                outcome=existing,
            )

        now = datetime.now(timezone.utc)
        conv.state = "RESOLVED"
        conv.closed_at = now
        conv.close_reason = outcome_type
        session.add(conv)
        if ndr:
            ndr.state = "RESOLVED"
            session.add(ndr)

        if actor.startswith("human:"):
            append_timeline(
                session,
                awb=conv.awb,
                event_type="HUMAN_ACTION",
                actor=actor,
                summary=f"Manual resolution: {outcome_type}",
                payload=payload,
                conversation_id=conversation_id,
                commit=False,
            )
        append_timeline(
            session,
            awb=conv.awb,
            event_type="TMS_WRITE_SUCCEEDED",
            actor=actor,
            summary=f"{outcome_type} write succeeded",
            payload={"status": status_code, "response": resp_body},
            conversation_id=conversation_id,
            commit=False,
        )
        session.commit()
        session.refresh(outcome)
        return ApplyOutcomeResult(
            ok=True,
            already_resolved=False,
            message=f"Resolved as {outcome_type}",
            outcome=outcome,
        )

    mark_failed(key, status_code, resp_body, target_engine=eng)
    conv.state = "ESCALATED"
    session.add(conv)
    if ndr:
        ndr.state = "ESCALATED"
        session.add(ndr)
    append_timeline(
        session,
        awb=conv.awb,
        event_type="TMS_WRITE_FAILED",
        actor=actor,
        summary=f"{outcome_type} write failed (HTTP {status_code})",
        payload={"status": status_code, "response": resp_body},
        conversation_id=conversation_id,
        commit=False,
    )
    session.commit()
    return ApplyOutcomeResult(
        ok=False,
        already_resolved=False,
        message=f"TMS write failed (HTTP {status_code})",
    )

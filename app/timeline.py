from typing import Any, Optional

from sqlalchemy import func
from sqlmodel import Session, select

from app.models import TimelineEvent


def append(
    session: Session,
    awb: str,
    event_type: str,
    actor: str,
    summary: str,
    payload: Optional[dict[str, Any]] = None,
    conversation_id: Optional[str] = None,
    *,
    commit: bool = True,
) -> TimelineEvent:
    """Append an ordered audit event to the per-shipment timeline."""
    max_seq = session.exec(
        select(func.max(TimelineEvent.seq)).where(TimelineEvent.awb == awb)
    ).one()
    next_seq = (max_seq or 0) + 1

    event = TimelineEvent(
        awb=awb,
        conversation_id=conversation_id,
        seq=next_seq,
        type=event_type,
        actor=actor,
        summary=summary,
        payload=payload or {},
    )
    session.add(event)
    if commit:
        session.commit()
        session.refresh(event)
    else:
        session.flush()
    return event

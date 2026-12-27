"""Single-worker reminder sweep. Run inside the chat app lifespan."""

from datetime import timedelta
from sqlmodel import Session, select
from app.agent.orchestrator import audit, finish, lock_for, send
from app.agent.playbooks import say
from app.config import settings
from data.seed import DEMO_PREFIX
from app.db import engine
from app.models import Conversation, NDREvent, Message, Shipment, OptOut, utc_now


def sweep(now=None, target=engine):
    cutoff = (now or utc_now()) - timedelta(hours=settings.reminder_after_hours)
    with Session(target) as s:
        ids = s.exec(
            select(Conversation.id).where(
                ~Conversation.awb.startswith(DEMO_PREFIX),
                Conversation.state == "OPEN", Conversation.last_message_at <= cutoff
            )
        ).all()
        for cid in ids:
            with lock_for(cid):
                c = s.get(Conversation, cid, populate_existing=True)
                if (
                    c.state != "OPEN"
                    or c.human_takeover
                    or c.last_message_at.replace(tzinfo=None)
                    > cutoff.replace(tzinfo=None)
                ):
                    continue
                if s.get(OptOut, s.get(Shipment, c.awb).phone):
                    continue
                if s.exec(
                    select(Message.id).where(
                        Message.conversation_id == cid, Message.direction == "in"
                    )
                ).first():
                    continue
                if not c.reminder_sent:
                    c.reminder_sent = True
                    send(s, c, say("reminder", c.language))
                else:
                    finish(s, c, "no_reply", {}, None)
                    ndr = s.get(NDREvent, c.ndr_event_id)
                    c.state = ndr.state = "ESCALATED"
                    c.human_takeover = True
                    c.closed_at = None
                    audit(s, c, "HUMAN_HANDOFF")

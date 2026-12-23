from sqlmodel import Session

from app.models import Conversation


def is_taken_over(session: Session, conversation_id: str) -> bool:
    """Return True when a human operator owns the conversation."""
    conv = session.get(Conversation, conversation_id)
    return bool(conv and conv.human_takeover)


def handle_inbound(session: Session, conversation_id: str, text: str) -> list[str]:
    """
    Agent entry point for an inbound customer message.

    Takeover is checked at the very top before any model or playbook work.
    """
    if is_taken_over(session, conversation_id):
        return []
    return []

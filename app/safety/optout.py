import re
from app.models import OptOut


def stop(text):
    return bool(
        re.match(
            r"^\s*(?:stop\b(?!\s+wasting)|unsubscribe\b|opt out\b|band karo|बंद करो|நிறுத்து)",
            text,
            re.I,
        )
    )


def suppress(session, phone, cid):
    if not session.get(OptOut, phone):
        session.add(OptOut(phone=phone, reason="STOP", source_conversation_id=cid))
        session.commit()

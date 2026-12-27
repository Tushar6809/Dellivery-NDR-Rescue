"""Import the pilot JSONL or stream the open TMS queue."""

import json
import sys
from sqlmodel import Session

from app.agent.language import LANGS
from app.db import engine, init_db
from app.models import Brand
from app.tms.client import TMSClient

BRANDS = (
    "boAt",
    "Bewakoof",
    "The Souled Store",
    "Sugar Cosmetics",
    "Bombay Shaving Co",
    "Lenskart Lite",
    "Snitch",
    "Mamaearth",
    "Wakefit",
    "Plum",
)
POLICIES = {
    name: dict(
        tone="warm" if name in ("Plum", "Mamaearth", "Wakefit") else "professional",
        languages=list(LANGS),
        allowed_actions=["reattempt", "address_update", "prepaid", "redirect", "rto"],
    )
    for name in BRANDS
}


def brand_for(session, name):
    brand = session.get(Brand, name)
    if not brand:
        brand = Brand(id=name, name=name, **POLICIES.get(name, POLICIES["boAt"]))
        session.add(brand)
        session.flush()
    return brand


def seed(events, tenant="local"):
    from app.agent.orchestrator import start

    init_db()
    with Session(engine) as session:
        for event in events:
            start(session, event, tenant)


# Reserved namespace on each row, including message/outcome conversation IDs.
# Works with existing databases without a column migration.
DEMO_PREFIX = "DEMO-"


def seed_demo_if_empty(target):
    from sqlmodel import SQLModel, select
    from app.agent.playbooks import say
    from app.models import (Shipment, NDREvent, Conversation, Message, Outcome,
                            TimelineEvent, utc_now)

    cases = [
        ("CUSTOMER_NOT_REACHABLE", "en", "Tomorrow morning, please.", "IN_PROGRESS", None),
        ("ADDRESS_ISSUE", "hi", "पता ठीक करने में मदद चाहिए।", "ESCALATED", None),
        ("COD_NOT_READY", "hi-Latn", "Haan, online payment karna hai.", "RESOLVED", "prepaid"),
        ("CUSTOMER_REFUSED", "ta", "ஆம், திருப்பி அனுப்புங்கள்.", "RESOLVED", "rto"),
        ("FUTURE_DELIVERY_REQUESTED", "en", "Can we try another day?", "IN_PROGRESS", None),
    ]
    with Session(target) as s:
        if any(s.exec(select(table).limit(1)).first() is not None
               for table in SQLModel.metadata.sorted_tables):
            return
        brand = Brand(id="DEMO-shop", name="Demo · Sample Store")
        s.add(brand)
        s.flush()
        for i, (reason, lang, reply, state, action) in enumerate(cases, 1):
            key = f"{DEMO_PREFIX}{i:03}"
            ship = Shipment(awb=key, brand_id=brand.id, phone=key,
                            customer_name=f"Demo customer {i}", address_line="Sample Street",
                            city="Bengaluru", state="KA", pincode="560001")
            s.add(ship)
            s.flush()
            event = NDREvent(tms_event_id=key, awb=key, failure_reason=reason, state=state)
            s.add(event)
            s.flush()
            conv = Conversation(id=key, awb=key, ndr_event_id=event.id, brand_id=brand.id,
                                language=lang, state=state, turn_count=3 if action else 2,
                                closed_at=utc_now() if action else None, close_reason=action)
            s.add(conv)
            s.flush()
            turns = [("agent", say(reason, lang)), ("customer", reply)]
            if action:
                turns.append(("agent", say("done", lang)))
                s.add(Outcome(conversation_id=key, outcome_type=action, tms_written=False,
                              evidence="Demo only", raw_model_json={"demo": True}))
            for seq, (sender, text) in enumerate(turns, 1):
                s.add(Message(conversation_id=key, seq=seq, sender=sender, language=lang,
                              direction="out" if sender == "agent" else "in", text=text))
            s.add(TimelineEvent(awb=key, conversation_id=key, seq=1, type="DEMO",
                                actor="demo", summary=f"Demo case · {state}", payload={"demo": True}))
        s.commit()


if __name__ == "__main__":
    if len(sys.argv) > 1:
        with open(sys.argv[1], encoding="utf8") as source:
            seed(map(json.loads, source))
    else:
        client = TMSClient()
        seed(client.events(), client.tenant)

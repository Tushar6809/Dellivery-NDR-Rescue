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


if __name__ == "__main__":
    if len(sys.argv) > 1:
        with open(sys.argv[1], encoding="utf8") as source:
            seed(map(json.loads, source))
    else:
        client = TMSClient()
        seed(client.events(), client.tenant)

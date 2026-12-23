from fastapi.testclient import TestClient
import pytest
from sqlmodel import Session, SQLModel, select

from app.agent.orchestrator import handle_inbound, is_taken_over
from app.db import build_engine, get_session
from app.main import app
from app.models import Brand, Conversation, IdempotencyKey, NDREvent, Outcome, Shipment, TimelineEvent


@pytest.fixture()
def client(tmp_path):
    db_file = tmp_path / "test_console.db"
    eng = build_engine(f"sqlite:///{db_file}")
    SQLModel.metadata.create_all(eng)

    with Session(eng) as s:
        s.add(Brand(id="brand_demo", name="Demo Brand"))
        s.add(
            Shipment(
                awb="AWB9001",
                brand_id="brand_demo",
                customer_name="Asha",
                phone="+919800009001",
                address_line="Flat 10, MG Road",
                pincode="560001",
                city="Bengaluru",
                state="KA",
            )
        )
        s.commit()
        ndr = NDREvent(
            tms_event_id="ev_9001",
            awb="AWB9001",
            failure_reason="CUSTOMER_NOT_REACHABLE",
        )
        s.add(ndr)
        s.commit()
        s.refresh(ndr)
        s.add(
            Conversation(
                id="conv_9001",
                awb="AWB9001",
                ndr_event_id=ndr.id,
                brand_id="brand_demo",
                language="hi-Latn",
            )
        )
        s.commit()

    def override_get_db():
        with Session(eng) as s:
            yield s

    from app.deps import get_db

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as tc:
        tc._test_engine = eng
        yield tc
    app.dependency_overrides.clear()


def _login(client: TestClient):
    resp = client.post(
        "/login",
        data={"username": "ops", "password": "changeme-ops-2026"},
        follow_redirects=False,
    )
    assert resp.status_code == 303


def test_root_and_login_flow(client: TestClient):
    assert client.get("/").status_code == 200
    assert client.get("/console", follow_redirects=False).status_code == 303
    assert client.post("/login", data={"username": "ops", "password": "bad"}).status_code == 401
    _login(client)
    assert client.get("/console").status_code == 200


def test_queue_filters_and_json(client: TestClient):
    _login(client)
    r = client.get("/console?q=AWB9001&language=hi-Latn")
    assert r.status_code == 200
    assert "AWB9001" in r.text

    r_miss = client.get("/console?q=DOES_NOT_EXIST")
    assert r_miss.status_code == 200
    assert "AWB9001" not in r_miss.text

    j = client.get("/api/console/queue.json").json()
    assert j["counts"]["total"] == 1
    assert j["items"][0]["awb"] == "AWB9001"


def test_takeover_stops_agent_and_manual_resolve_is_idempotent(client: TestClient):
    _login(client)

    # Takeover
    r_to = client.post("/console/conversations/conv_9001/takeover", follow_redirects=False)
    assert r_to.status_code == 303
    with Session(client._test_engine) as s:
        assert is_taken_over(s, "conv_9001") is True
        assert handle_inbound(s, "conv_9001", "kal bhej do") == []

    # Manual resolve twice -> 1 outcome, 1 idempotency key
    form = {
        "outcome_type": "NEW_SLOT",
        "new_slot_date": "2026-12-24",
        "new_slot_window": "evening",
        "evidence": "Customer confirmed on call",
    }
    r1 = client.post("/console/conversations/conv_9001/action", data=form, follow_redirects=False)
    assert r1.status_code == 303
    assert "Resolved" in r1.headers["location"]

    r2 = client.post("/console/conversations/conv_9001/action", data=form, follow_redirects=False)
    assert r2.status_code == 303
    assert "Already+resolved" in r2.headers["location"]

    with Session(client._test_engine) as s:
        assert len(s.exec(select(Outcome).where(Outcome.conversation_id == "conv_9001")).all()) == 1
        assert len(s.exec(select(IdempotencyKey).where(IdempotencyKey.awb == "AWB9001")).all()) == 1
        ev_types = [e.type for e in s.exec(select(TimelineEvent).where(TimelineEvent.awb == "AWB9001")).all()]
        assert "TAKEOVER" in ev_types
        assert "HUMAN_ACTION" in ev_types
        assert "TMS_WRITE_ATTEMPTED" in ev_types
        assert "TMS_WRITE_SUCCEEDED" in ev_types

    # Metrics & shipment timeline
    m = client.get("/console/metrics")
    assert m.status_code == 200
    assert "Rescued %" in m.text

    tl = client.get("/console/shipments/AWB9001")
    assert tl.status_code == 200
    assert "HUMAN_ACTION" in tl.text

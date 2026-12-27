from fastapi.testclient import TestClient
from datetime import timedelta
import json
import httpx
import pytest
from app.agent.outcome import today
from app.routes.eval_api import _clients
from app.tms.client import TMSClient, write_key
from app.metrics import compute_metrics
from data.seed import seed_demo_if_empty
from sqlmodel import Session, SQLModel, select

from app.agent.orchestrator import handle_inbound, is_taken_over
from app.db import build_engine, get_session
from app.main import app
from app.models import Brand, Conversation, IdempotencyKey, NDREvent, Outcome, Shipment, TimelineEvent


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("CONSOLE_PASSWORD", "test-only")
    requests = []

    def transport(request):
        requests.append(request)
        return httpx.Response(200, json={"serviceable": True})

    tms = TMSClient("sandbox-test", transport=httpx.MockTransport(transport))
    monkeypatch.setitem(_clients, "conv_9001", tms)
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
            tms_event_id=tms.tenant + ":ev_9001",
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
        tc.requests_sent = requests
        yield tc
    app.dependency_overrides.clear()


def _login(client: TestClient):
    resp = client.post(
        "/login",
        data={"username": "ops", "password": "test-only"},
        follow_redirects=False,
    )
    assert resp.status_code == 303


def test_root_and_login_flow(client: TestClient):
    root = client.get("/", follow_redirects=False)
    assert root.status_code == 303
    assert root.headers["location"] == "/login"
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
    day = today() + timedelta(days=1 if today().weekday() == 6 else 0)
    form = {
        "outcome_type": "NEW_SLOT",
        "new_slot_date": day.isoformat(),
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

    request, = client.requests_sent
    assert request.url.path == "/v1/shipments/AWB9001/reattempt"
    body = {"date": day.isoformat(), "slot": "evening", "note": "Customer confirmed"}
    assert json.loads(request.content) == body
    assert request.headers["Idempotency-Key"] == write_key("AWB9001", "reattempt", body)
    assert ev_types.count("TMS_WRITE_SUCCEEDED") == 1

    # Metrics & shipment timeline
    m = client.get("/console/metrics")
    assert m.status_code == 200
    assert "Rescued %" in m.text
    assert "100.0%" in m.text

    tl = client.get("/console/shipments/AWB9001")
    assert tl.status_code == 200
    assert "HUMAN_ACTION" in tl.text


def test_demo_and_resolved_percentage(tmp_path):
    engine = build_engine(f"sqlite:///{tmp_path / 'metrics.db'}")
    SQLModel.metadata.create_all(engine)
    seed_demo_if_empty(engine)
    seed_demo_if_empty(engine)
    with Session(engine) as s:
        assert len(s.exec(select(Conversation)).all()) == 5
        assert all(not o.tms_written for o in s.exec(select(Outcome)))
        assert not any(compute_metrics(s).values())
        for i in range(4):
            awb = f"live-{i}"
            ndr = NDREvent(awb=awb, tms_event_id=awb, failure_reason="ADDRESS_ISSUE")
            s.add(ndr)
            s.flush()
            if i < 3:
                s.add(Conversation(id=awb, awb=awb, brand_id="live", ndr_event_id=ndr.id,
                                   state="RESOLVED" if i < 2 else "OPEN"))
        s.commit()
        metrics = compute_metrics(s)
        assert (metrics["total_ndrs"], metrics["resolved"], metrics["contacted"]) == (4, 2, 3)
        assert metrics["rescued_pct"] == 66.7


def test_demo_cannot_write_or_enter_eval(client, monkeypatch):
    monkeypatch.setenv("EVAL_MODE", "true")
    _login(client)
    eng = client._test_engine
    seed_demo_if_empty(eng)
    with Session(eng) as s:
        assert len(s.exec(select(Conversation)).all()) == 1
        conv = s.get(Conversation, "conv_9001")
        conv.awb = "DEMO-001"
        s.commit()
    r = client.post("/console/conversations/conv_9001/action", data={"outcome_type":"REFUSED"})
    assert r.status_code == 403
    r = client.post("/api/eval/conversations", json={"awb":"DEMO-001","tms_api_key":"test"})
    assert r.status_code == 404
    assert not client.requests_sent


def test_failed_write_does_not_resolve(client, monkeypatch):
    _login(client)
    monkeypatch.setattr(_clients["conv_9001"], "writer", lambda *args: (503, {}))
    r = client.post("/console/conversations/conv_9001/action",
                    data={"outcome_type":"REFUSED"}, follow_redirects=False)
    assert "not+confirmed" in r.headers["location"]
    with Session(client._test_engine) as s:
        assert s.get(Conversation, "conv_9001").state == "ESCALATED"
        assert not s.exec(select(Outcome)).all()
        assert "TMS_WRITE_FAILED" in [e.type for e in s.exec(select(TimelineEvent))]


def test_password_unset_rejects_login(client, monkeypatch):
    monkeypatch.delenv("CONSOLE_PASSWORD")
    assert client.post("/login", data={"username":"ops","password":"test-only"}).status_code == 401


def test_manual_after_reminder_timeout(client):
    from app.models import utc_now
    from app.scheduler import sweep

    _login(client)
    engine = client._test_engine
    sweep(utc_now() + timedelta(days=1), engine)
    sweep(utc_now() + timedelta(days=2), engine)
    path = "/console/conversations/conv_9001"
    assert 'name="outcome_type"' in client.get(path).text
    r = client.post(path + "/action", data={"outcome_type":"PREPAID_SWITCH"},
                    follow_redirects=False)
    assert "Resolved" in r.headers["location"]
    request, = client.requests_sent
    assert request.url.path.endswith("/payment-mode")
    with Session(engine) as s:
        outcome = s.exec(select(Outcome)).one()
        assert outcome.outcome_type == "prepaid" and outcome.tms_written


def test_manual_address_checks_pin_then_writes(client):
    _login(client)
    client.post("/console/conversations/conv_9001/action", data={
        "outcome_type": "ADDRESS_FIX", "pincode": "560001",
        "address_line": "1 Example St", "landmark": "School",
    }, follow_redirects=False)
    lookup, write = client.requests_sent
    assert lookup.url.path == "/v1/pincodes/560001"
    assert write.url.path == "/v1/shipments/AWB9001/address"
    assert json.loads(write.content)["city"] == "Bengaluru"

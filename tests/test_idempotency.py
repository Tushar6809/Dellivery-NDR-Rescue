from fastapi.testclient import TestClient
import pytest
from sqlmodel import Session, SQLModel, select

from app.db import build_engine
from app.idempotency import IdempotencyConflictError, get_or_create, mark_succeeded
from app.main import app
from app.models import IdempotencyKey


@pytest.fixture()
def test_engine(tmp_path):
    db_file = tmp_path / "test_idempotency.db"
    eng = build_engine(f"sqlite:///{db_file}")
    SQLModel.metadata.create_all(eng)
    return eng


def test_same_key_same_body_replays_first_response_with_one_row(test_engine):
    key = "reschedule:AWB1000234:1"
    body = {"awb": "AWB1000234", "date": "2026-12-22", "window": "18:00-21:00"}

    first = get_or_create(key, "tms.reschedule", "AWB1000234", body, target_engine=test_engine)
    assert first.is_replay is False
    assert first.state == "IN_FLIGHT"

    stored_payload = {"ok": True, "reschedule_id": "rs_001"}
    mark_succeeded(key, 200, stored_payload, target_engine=test_engine)

    second = get_or_create(key, "tms.reschedule", "AWB1000234", body, target_engine=test_engine)
    assert second.is_replay is True
    assert second.state == "SUCCEEDED"
    assert second.response_status == 200
    assert second.response_body == stored_payload

    with Session(test_engine) as session:
        rows = session.exec(select(IdempotencyKey)).all()
        assert len(rows) == 1
        assert rows[0].key == key
        assert rows[0].response_body == stored_payload


def test_same_key_different_body_raises_conflict(test_engine):
    key = "reschedule:AWB1000234:2"
    body_one = {"awb": "AWB1000234", "date": "2026-12-22", "window": "18:00-21:00"}
    body_two = {"awb": "AWB1000234", "date": "2026-12-23", "window": "10:00-13:00"}

    first = get_or_create(key, "tms.reschedule", "AWB1000234", body_one, target_engine=test_engine)
    assert first.is_replay is False
    mark_succeeded(key, 200, {"ok": True}, target_engine=test_engine)

    with pytest.raises(IdempotencyConflictError):
        get_or_create(key, "tms.reschedule", "AWB1000234", body_two, target_engine=test_engine)


def test_healthz_returns_ok_and_db_true():
    with TestClient(app) as client:
        resp = client.get("/healthz")
        assert resp.status_code == 200
        assert resp.json() == {"status": "ok", "db": True}

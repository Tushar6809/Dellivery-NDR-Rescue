from datetime import date, datetime, timezone
from typing import Any, Optional

from sqlalchemy import Column, JSON, Text
from sqlmodel import Field, SQLModel


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Brand(SQLModel, table=True):
    __tablename__ = "brands"

    id: str = Field(primary_key=True)
    name: str
    tone: str = "warm-professional"
    allowed_actions: list[str] = Field(
        default_factory=lambda: ["reschedule", "address_fix", "prepaid"],
        sa_column=Column(JSON, nullable=False),
    )
    languages: list[str] = Field(
        default_factory=lambda: ["en", "hi", "hi-Latn", "ta"],
        sa_column=Column(JSON, nullable=False),
    )
    created_at: datetime = Field(default_factory=utc_now)


class Shipment(SQLModel, table=True):
    __tablename__ = "shipments"

    awb: str = Field(primary_key=True)
    brand_id: str = Field(foreign_key="brands.id")
    customer_name: str
    phone: str
    address_line: str
    landmark: Optional[str] = None
    pincode: str = Field(max_length=6)
    city: str
    state: str
    payment_mode: str = "COD"
    order_value_inr: int = 0
    status: str = "NDR"
    updated_at: datetime = Field(default_factory=utc_now)


class NDREvent(SQLModel, table=True):
    __tablename__ = "ndr_events"

    id: Optional[int] = Field(default=None, primary_key=True)
    tms_event_id: str = Field(unique=True, index=True)
    awb: str = Field(foreign_key="shipments.awb", index=True)
    failure_reason: str
    attempt_no: int = 1
    courier_notes: str = ""
    occurred_at: datetime = Field(default_factory=utc_now)
    state: str = "NEW"
    created_at: datetime = Field(default_factory=utc_now)


class Conversation(SQLModel, table=True):
    __tablename__ = "conversations"

    id: str = Field(primary_key=True)
    awb: str = Field(foreign_key="shipments.awb", index=True)
    ndr_event_id: int = Field(foreign_key="ndr_events.id")
    brand_id: str = Field(foreign_key="brands.id")
    language: str = "hi-Latn"
    state: str = "OPEN"
    turn_count: int = 0
    reminder_sent: bool = False
    human_takeover: bool = False
    human_user: Optional[str] = None
    close_reason: Optional[str] = None
    started_at: datetime = Field(default_factory=utc_now)
    last_message_at: datetime = Field(default_factory=utc_now)
    closed_at: Optional[datetime] = None


class Message(SQLModel, table=True):
    __tablename__ = "messages"

    id: Optional[int] = Field(default=None, primary_key=True)
    conversation_id: str = Field(foreign_key="conversations.id", index=True)
    seq: int
    direction: str
    sender: str
    text: str = Field(sa_column=Column(Text, nullable=False))
    language: str
    tms_write_id: Optional[str] = None
    created_at: datetime = Field(default_factory=utc_now)


class Outcome(SQLModel, table=True):
    __tablename__ = "outcomes"

    id: Optional[int] = Field(default=None, primary_key=True)
    conversation_id: str = Field(foreign_key="conversations.id", unique=True)
    outcome_type: str
    new_slot_date: Optional[date] = None
    new_slot_window: Optional[str] = None
    address_line: Optional[str] = None
    landmark: Optional[str] = None
    pincode: Optional[str] = None
    city: Optional[str] = None
    pincode_serviceable: Optional[bool] = None
    prepaid_link_sent: Optional[bool] = None
    confidence: float = 0.0
    evidence: str = Field(default="", sa_column=Column(Text, nullable=False))
    raw_model_json: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    tms_written: bool = False
    created_at: datetime = Field(default_factory=utc_now)


class TimelineEvent(SQLModel, table=True):
    __tablename__ = "timeline_events"

    id: Optional[int] = Field(default=None, primary_key=True)
    awb: str = Field(foreign_key="shipments.awb", index=True)
    conversation_id: Optional[str] = Field(default=None, foreign_key="conversations.id")
    seq: int
    type: str
    actor: str
    summary: str
    payload: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    created_at: datetime = Field(default_factory=utc_now)


class IdempotencyKey(SQLModel, table=True):
    __tablename__ = "idempotency_keys"

    key: str = Field(primary_key=True)
    operation: str
    awb: str
    request_hash: str
    state: str = "IN_FLIGHT"
    response_status: Optional[int] = None
    response_body: Optional[dict[str, Any]] = Field(default=None, sa_column=Column(JSON, nullable=True))
    attempts: int = 1
    created_at: datetime = Field(default_factory=utc_now)
    completed_at: Optional[datetime] = None


class OptOut(SQLModel, table=True):
    __tablename__ = "opt_outs"

    phone: str = Field(primary_key=True)
    reason: str
    source_conversation_id: str
    created_at: datetime = Field(default_factory=utc_now)


class EvalRun(SQLModel, table=True):
    __tablename__ = "eval_runs"

    id: str = Field(primary_key=True)
    started_at: datetime = Field(default_factory=utc_now)
    finished_at: Optional[datetime] = None
    model: str
    sample_size: int = 0
    outcome_accuracy: float = 0.0
    containment_rate: float = 0.0
    cost_inr_total: float = 0.0
    cost_inr_per_rescue: float = 0.0
    passed: bool = False
    criterion: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))


class EvalResult(SQLModel, table=True):
    __tablename__ = "eval_results"

    id: Optional[int] = Field(default=None, primary_key=True)
    run_id: str = Field(foreign_key="eval_runs.id", index=True)
    sample_id: str
    expected_outcome: str
    predicted_outcome: str
    language: str
    failure_class: Optional[str] = None
    cost_inr: float = 0.0
    latency_ms: int = 0

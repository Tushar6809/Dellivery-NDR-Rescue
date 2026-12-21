from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import time
from typing import Any, Optional

from sqlalchemy.exc import IntegrityError
from sqlmodel import Session

from app.db import engine as default_engine
from app.models import IdempotencyKey


class IdempotencyConflictError(ValueError):
    """Raised when an idempotency key is reused with a different request body."""


class IdempotencyInFlightTimeoutError(TimeoutError):
    """Raised when an in-flight idempotency key does not complete within the poll window."""


@dataclass
class IdempotencyResult:
    key: str
    state: str
    is_replay: bool
    response_status: Optional[int]
    response_body: Optional[dict[str, Any]]
    attempts: int


def compute_request_hash(body: Any) -> str:
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _to_result(row: IdempotencyKey, *, is_replay: bool) -> IdempotencyResult:
    return IdempotencyResult(
        key=row.key,
        state=row.state,
        is_replay=is_replay,
        response_status=row.response_status,
        response_body=row.response_body,
        attempts=row.attempts,
    )


def get_or_create(
    key: str,
    operation: str,
    awb: str,
    body: Any,
    *,
    target_engine=None,
    poll_timeout_s: float = 20.0,
    poll_interval_s: float = 0.1,
) -> IdempotencyResult:
    """
    Insert an IN_FLIGHT idempotency row in a transaction, or replay/reject if the key exists.

    - Same key + different body hash -> raises IdempotencyConflictError.
    - Same key + same body hash + SUCCEEDED -> returns stored response with is_replay=True.
    - Same key + same body hash + IN_FLIGHT -> polls up to poll_timeout_s for completion.
    """
    eng = target_engine or default_engine
    request_hash = compute_request_hash(body)

    with Session(eng) as session:
        row = IdempotencyKey(
            key=key,
            operation=operation,
            awb=awb,
            request_hash=request_hash,
            state="IN_FLIGHT",
            attempts=1,
        )
        session.add(row)
        try:
            session.commit()
            session.refresh(row)
            return _to_result(row, is_replay=False)
        except IntegrityError:
            session.rollback()

    deadline = time.monotonic() + poll_timeout_s
    while True:
        with Session(eng) as session:
            existing = session.get(IdempotencyKey, key)
            if existing is None:
                # Row disappeared concurrently; retry creation once.
                return get_or_create(
                    key,
                    operation,
                    awb,
                    body,
                    target_engine=eng,
                    poll_timeout_s=max(0.0, deadline - time.monotonic()),
                    poll_interval_s=poll_interval_s,
                )
            if existing.request_hash != request_hash:
                raise IdempotencyConflictError(
                    f"Idempotency key '{key}' already used with a different request body."
                )
            if existing.state != "IN_FLIGHT":
                return _to_result(existing, is_replay=True)

        if time.monotonic() >= deadline:
            raise IdempotencyInFlightTimeoutError(
                f"Idempotency key '{key}' remained IN_FLIGHT for over {poll_timeout_s}s."
            )
        time.sleep(poll_interval_s)


def mark_succeeded(
    key: str,
    response_status: int,
    response_body: dict[str, Any],
    *,
    target_engine=None,
) -> IdempotencyKey:
    """Persist the completed response so future duplicate calls replay it."""
    eng = target_engine or default_engine
    with Session(eng) as session:
        row = session.get(IdempotencyKey, key)
        if row is None:
            raise KeyError(f"Unknown idempotency key: {key}")
        row.state = "SUCCEEDED"
        row.response_status = response_status
        row.response_body = response_body
        row.completed_at = datetime.now(timezone.utc)
        session.add(row)
        session.commit()
        session.refresh(row)
        return row


def mark_failed(
    key: str,
    response_status: Optional[int] = None,
    response_body: Optional[dict[str, Any]] = None,
    *,
    target_engine=None,
) -> IdempotencyKey:
    """Mark an idempotency key as FAILED after retries/reconciliation are exhausted."""
    eng = target_engine or default_engine
    with Session(eng) as session:
        row = session.get(IdempotencyKey, key)
        if row is None:
            raise KeyError(f"Unknown idempotency key: {key}")
        row.state = "FAILED"
        row.response_status = response_status
        row.response_body = response_body
        row.completed_at = datetime.now(timezone.utc)
        session.add(row)
        session.commit()
        session.refresh(row)
        return row

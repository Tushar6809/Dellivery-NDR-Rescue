"""Synchronous evaluation API. Never fall back to a server key for an eval."""

import os
from threading import RLock

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session

from app.db import get_session
from app.schemas import Start, Turn, Replies, Started
from app.agent.orchestrator import start, handle_inbound
from app.tms.client import TMSClient, TMSError

router = APIRouter(prefix="/api/eval")
_clients = {}
_lock = RLock()


def enabled():
    if os.getenv("EVAL_MODE", "").lower() != "true":
        raise HTTPException(404)


@router.post("/conversations", response_model=Started, dependencies=[Depends(enabled)])
def create(body: Start, session: Session = Depends(get_session)):
    client = TMSClient(body.tms_api_key.get_secret_value())
    try:
        event = client.find(body.awb)
    except TMSError:
        raise HTTPException(502, "Shipment lookup failed") from None
    if not event:
        raise HTTPException(404, "Open NDR not found")
    with _lock:
        try:
            cid, replies = start(session, event, client.tenant)
        except TMSError as exc:
            raise HTTPException(exc.status, "Shipment conflict") from None
        _clients[cid] = client
    return Started(conversation_id=cid, messages=[{"text": t} for t in replies])


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=Replies,
    dependencies=[Depends(enabled)],
)
def message(conversation_id: str, body: Turn, session: Session = Depends(get_session)):
    with _lock:
        client = _clients.get(conversation_id)
    if client is None:
        raise HTTPException(404, "Unknown conversation")
    try:
        replies = handle_inbound(session, conversation_id, body.text, client)
    except TMSError:
        raise HTTPException(502, "TMS operation failed") from None
    return Replies(messages=[{"text": t} for t in replies])

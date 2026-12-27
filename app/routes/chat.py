"""ASGI entry point that composes the original app without editing main.py."""

import asyncio
from contextlib import asynccontextmanager, suppress
import logging
import os

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from sqlmodel import Session, select

from app.agent.orchestrator import handle_inbound
from app.db import get_session
from app.main import app
from app.models import Conversation, Message, NDREvent
from app.routes import eval_api
from app.scheduler import sweep
from app.schemas import Turn
from app.tms.client import TMSClient, TMSError

router = APIRouter(prefix="/chat")
original = app.router.lifespan_context


async def reminders():
    while True:
        try:
            await asyncio.to_thread(sweep)
        except Exception:
            logging.warning("Reminder sweep failed")
        await asyncio.sleep(60)


@asynccontextmanager
async def lifespan(application):
    async with original(application):
        task = asyncio.create_task(reminders())
        try:
            yield
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task


@router.get("/{cid}", response_class=HTMLResponse)
def page(cid: str):
    return """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width, initial-scale=1">
    <title>Delivery support</title><style>body{margin:auto;max-width:36rem;background:#ede9df;font:17px system-ui}
    header,button{background:#00675b;color:white;padding:1rem;border:0}p{width:fit-content;max-width:78%;
    padding:.8rem;margin:1rem;background:white;border-radius:1rem;overflow-wrap:anywhere}
    .in{background:#d6ffca;margin-left:auto}form{display:flex;position:sticky;bottom:0}
    input{flex:1;padding:1rem;border:none}</style><header>Delivery support</header><main></main>
    <form><input required maxlength=2000 aria-label="Message"><button>Send</button></form><output></output>
    <script>const url=location.pathname+'/messages', box=document.querySelector('main'),
    form=document.querySelector('form'),input=form.querySelector('input'),statusBox=document.querySelector('output');
    async function refresh(){let r=await fetch(url,{cache:'no-store'});if(!r.ok){statusBox.textContent='Chat unavailable';return}
    box.replaceChildren(...(await r.json()).map(m=>{let p=document.createElement('p');
    p.textContent=m.text;p.className=m.direction;return p}))}
    form.onsubmit=async e=>{e.preventDefault();if(input.disabled)return;input.disabled=true;
    try{let r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text:input.value})});
    if(!r.ok)throw Error();input.value='';statusBox.textContent='';await refresh()}
    catch{statusBox.textContent='Could not confirm delivery update.'}finally{input.disabled=false;input.focus()}};
    refresh();setInterval(refresh,5000)</script>"""


@router.get("/{cid}/messages")
def history(cid: str, s: Session = Depends(get_session)):
    if not s.get(Conversation, cid):
        raise HTTPException(404)
    return [
        {"text": m.text, "direction": m.direction}
        for m in s.exec(
            select(Message).where(Message.conversation_id == cid).order_by(Message.seq)
        )
    ]


@router.post("/{cid}/messages")
def post(cid: str, body: Turn, s: Session = Depends(get_session)):
    c = s.get(Conversation, cid)
    if not c:
        raise HTTPException(404)
    client = eval_api._clients.get(cid) or TMSClient()
    if not s.get(NDREvent, c.ndr_event_id).tms_event_id.startswith(client.tenant + ":"):
        raise HTTPException(409, "Session key unavailable")
    try:
        return {
            "messages": [{"text": t} for t in handle_inbound(s, cid, body.text, client)]
        }
    except TMSError:
        raise HTTPException(502, "TMS operation failed") from None


app.router.lifespan_context = lifespan
app.include_router(router)
if os.getenv("EVAL_MODE", "").lower() == "true":
    app.include_router(eval_api.router)

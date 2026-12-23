from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse

from app.db import init_db
from app.deps import ConsoleAuthRedirect
from app.routes.console import router as console_router
from app.routes.health import router as health_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="NDR Rescue", version="0.1.0", lifespan=lifespan)


@app.exception_handler(ConsoleAuthRedirect)
def handle_console_auth_redirect(request: Request, exc: ConsoleAuthRedirect):
    return RedirectResponse(url="/login", status_code=303)


app.include_router(health_router)
app.include_router(console_router)


@app.get("/")
def root() -> dict:
    return {"status": "ok", "service": "ndr-rescue", "health": "/healthz"}

from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.db import init_db
from app.routes.health import router as health_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="NDR Rescue", version="0.1.0", lifespan=lifespan)
app.include_router(health_router)


@app.get("/")
def root() -> dict:
    return {"status": "ok", "service": "ndr-rescue", "health": "/healthz"}

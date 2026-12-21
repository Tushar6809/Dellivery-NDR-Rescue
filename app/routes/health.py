from fastapi import APIRouter

from app.db import check_db_health

router = APIRouter()


@router.get("/healthz")
def healthz() -> dict:
    db_ok = check_db_health()
    return {"status": "ok" if db_ok else "degraded", "db": db_ok}

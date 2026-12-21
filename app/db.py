from collections.abc import Generator
from sqlalchemy import text
from sqlmodel import Session, SQLModel, create_engine

from app.config import settings


def _normalize_database_url(url: str) -> str:
    """Ensure Postgres URLs use the psycopg v3 driver when no driver is specified."""
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def build_engine(database_url: str | None = None):
    url = _normalize_database_url(database_url or settings.database_url)
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    return create_engine(url, echo=False, pool_pre_ping=True, connect_args=connect_args)


engine = build_engine()


def init_db(target_engine=None) -> None:
    """Create all SQLModel tables on startup."""
    import app.models  # noqa: F401 - ensure all models are registered on SQLModel.metadata

    SQLModel.metadata.create_all(target_engine or engine)


def get_session() -> Generator[Session, None, None]:
    with Session(engine) as session:
        yield session


def check_db_health(target_engine=None) -> bool:
    """Run a lightweight query to verify database connectivity."""
    try:
        with Session(target_engine or engine) as session:
            session.exec(text("SELECT 1"))
        return True
    except Exception:
        return False

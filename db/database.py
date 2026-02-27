from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from contextlib import contextmanager
from typing import Generator

from db.models import Base
from utils.logger import get_logger

logger = get_logger(__name__)

_engine = None
_SessionFactory = None


def init_db(database_url: str | None = None) -> None:
    """Initialisiert die Datenbankverbindung und erstellt alle Tabellen."""
    global _engine, _SessionFactory

    from config.settings import settings
    url = database_url or settings.DATABASE_URL

    _engine = create_engine(
        url,
        connect_args={"check_same_thread": False} if url.startswith("sqlite") else {},
        echo=False,
    )
    _SessionFactory = sessionmaker(bind=_engine, expire_on_commit=False)
    Base.metadata.create_all(_engine)
    logger.info("Datenbank initialisiert", url=url)


def get_engine():
    if _engine is None:
        init_db()
    return _engine


def get_session_factory():
    if _SessionFactory is None:
        init_db()
    return _SessionFactory


@contextmanager
def get_session() -> Generator[Session, None, None]:
    """Context Manager für Datenbank-Sessions mit automatischem Commit/Rollback."""
    factory = get_session_factory()
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()

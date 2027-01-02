from collections.abc import Generator

from sqlalchemy import Connection, create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings


class Base(DeclarativeBase):
    pass


engine_kwargs = {}
if settings.database_url.startswith("sqlite"):
    engine_kwargs["connect_args"] = {"check_same_thread": False}

engine = create_engine(settings.database_url, pool_pre_ping=True, **engine_kwargs)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    import app.models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    with engine.begin() as connection:
        ensure_schema(connection)


def ensure_schema(connection: Connection) -> None:
    """Add columns and indexes that create_all does not add to a database made by an older version."""
    for table, column, definition in (
        ("users", "must_change_password", "BOOLEAN NOT NULL DEFAULT FALSE"),
        ("alerts", "source_device", "VARCHAR(255)"),
    ):
        if column not in {existing["name"] for existing in inspect(connection).get_columns(table)}:
            connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {definition}"))
    connection.execute(text("CREATE INDEX IF NOT EXISTS ix_alert_identity ON alerts (source, source_device, source_ref)"))

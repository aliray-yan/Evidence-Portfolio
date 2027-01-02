import os

# Set before the app is imported: it refuses to start without real secrets.
os.environ.update(SECRET_KEY="test-only-secret-key-" + "s" * 32, JWT_SECRET_KEY="test-only-jwt-key-" + "j" * 32, DATABASE_URL="sqlite://")
os.environ.pop("EDR_INGEST_API_KEY", None)

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
import app.models  # noqa: F401


@pytest.fixture()
def db_session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine)
    db = TestingSession()
    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(engine)

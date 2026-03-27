"""
Shared test fixtures.
Uses an in-memory SQLite DB so tests run without any external dependencies.
"""
import json
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.main import app
from app.database import Base, get_db
from app.models.db_models import WorkflowConfig

TEST_DB_URL = "sqlite:///./test_workflow.db"

engine = create_engine(TEST_DB_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(scope="session", autouse=True)
def setup_test_db():
    Base.metadata.create_all(bind=engine)
    _seed_test_configs()
    yield
    Base.metadata.drop_all(bind=engine)


def _seed_test_configs():
    import glob, os
    db = TestingSessionLocal()
    configs_dir = os.path.join(os.path.dirname(__file__), "../app/workflow_configs")
    for path in glob.glob(f"{configs_dir}/*.json"):
        with open(path) as f:
            data = json.load(f)
        if not db.query(WorkflowConfig).filter_by(id=data["id"]).first():
            db.add(WorkflowConfig(id=data["id"], name=data["name"], version=data.get("version", "1.0"), config=data))
    db.commit()
    db.close()


@pytest.fixture
def client():
    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()

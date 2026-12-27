"""Shared pytest fixtures for CampusFlow backend tests."""

from collections.abc import Generator
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.time_utils import utcnow
from app.db.base import Base
from app.db.seed import seed_categories
from app.db.session import get_db
from app.main import create_app

TEST_ADMIN_KEY = "test-admin-key-123"


@pytest.fixture()
def test_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "test_campusflow.db"
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file}")
    monkeypatch.setenv("UPLOAD_DIR", str(upload_dir))
    monkeypatch.setenv("ADMIN_API_KEY", TEST_ADMIN_KEY)
    monkeypatch.setenv("SECRET_KEY", "test-secret-key-for-jwt-signing-at-least-32-bytes")
    monkeypatch.setenv("AUTO_CREATE_TABLES", "false")
    monkeypatch.setenv("MAX_UPLOAD_SIZE_MB", "1")
    monkeypatch.setenv("ORGANIZER_ALLOWLIST_EMAILS", "allowlisted.lead2023@vitstudent.ac.in")
    get_settings.cache_clear()

    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _enable_sqlite_fks(dbapi_connection, _connection_record):  # type: ignore[no-untyped-def]
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, class_=Session)
    Base.metadata.create_all(bind=engine)
    with TestingSessionLocal() as db:
        seed_categories(db)
        db.commit()

    yield {"engine": engine, "session_factory": TestingSessionLocal, "upload_dir": upload_dir}
    engine.dispose()
    get_settings.cache_clear()


@pytest.fixture()
def client(test_env) -> Generator[TestClient, None, None]:
    app = create_app()
    TestingSessionLocal = test_env["session_factory"]

    def _override_get_db() -> Generator[Session, None, None]:
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture()
def admin_headers() -> dict[str, str]:
    return {"X-Admin-API-Key": TEST_ADMIN_KEY}


def register_user(
    client: TestClient,
    *,
    email: str,
    password: str = "StrongPass123!",
    full_name: str = "Test User",
    reg_number: str | None = "24BCE0001",
    role: str = "student",
    organization_name: str | None = None,
    interest_categories: list[str] | None = None,
) -> dict:
    payload: dict = {
        "email": email,
        "password": password,
        "full_name": full_name,
        "reg_number": reg_number,
        "role": role,
        "interest_categories": interest_categories or [],
    }
    if organization_name is not None:
        payload["organization_name"] = organization_name
    resp = client.post("/api/v1/auth/register", json=payload)
    assert resp.status_code == 201, resp.text
    return resp.json()


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def verified_organizer(client: TestClient, admin_headers: dict[str, str]) -> dict:
    data = register_user(
        client,
        email="aiden.test2023@vitstudent.ac.in",
        full_name="Aiden Sharma",
        reg_number="23BCE0412",
        role="organizer",
        organization_name="IEEE-VIT",
    )
    user_id = data["user"]["id"]
    verify_resp = client.post(
        f"/api/v1/admin/organizers/{user_id}/verify",
        headers=admin_headers,
        json={"decision": "approved"},
    )
    assert verify_resp.status_code == 200, verify_resp.text
    return data


@pytest.fixture()
def second_organizer(client: TestClient, admin_headers: dict[str, str]) -> dict:
    data = register_user(
        client,
        email="other.org2023@vitstudent.ac.in",
        full_name="Riya Sen",
        reg_number="23BCE0999",
        role="organizer",
        organization_name="CodeChef-VIT",
    )
    verify_resp = client.post(
        f"/api/v1/admin/organizers/{data['user']['id']}/verify",
        headers=admin_headers,
        json={"decision": "approved"},
    )
    assert verify_resp.status_code == 200, verify_resp.text
    return data


def make_event_payload(**overrides) -> dict:
    start = utcnow() + timedelta(days=5)
    end = start + timedelta(hours=2)
    base = {
        "title": "Intro to FastAPI",
        "short_description": "Hands-on backend workshop with Python, SQLAlchemy, and testing.",
        "long_description": "Bring your laptop with Python 3.11+ installed.",
        "category_slug": "workshop",
        "event_start_at": start.isoformat(),
        "event_end_at": end.isoformat(),
        "cover_image_url": "https://example.com/banner.png",
        "links": [{"label": "GitHub Repo", "url": "https://github.com/example/fastapi"}],
        "contact_email": "events@ieeevit.org",
        "contact_phone": "+91-9876543210",
        "venue": "SJT 423",
        "capacity": 50,
        "publish_now": True,
    }
    base.update(overrides)
    return base

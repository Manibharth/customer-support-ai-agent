"""Test fixtures.

Unit tests run against an isolated temporary SQLite database, ChromaDB directory and
upload folder, with a deterministic ``FakeLLM`` (no Ollama needed). Tests marked
``ollama`` use the real local model and are run separately (``make test-integration``).
"""
from __future__ import annotations

import os
import secrets
import shutil
import sys
import tempfile
import uuid
from pathlib import Path

import pytest

_TMP = Path(tempfile.mkdtemp(prefix="csa-tests-"))
_INTEGRATION = any("ollama" in a for a in sys.argv) and not any("not ollama" in a for a in sys.argv)
os.environ.update({
    "SECRET_KEY": secrets.token_urlsafe(48),
    "DATABASE_URL": f"sqlite:///{_TMP / 'test.db'}",
    "CHROMA_DIR": str(_TMP / "chroma"),
    "UPLOAD_DIR": str(_TMP / "uploads"),
    "LOG_DIR": str(_TMP / "logs"),
    "LLM_PROVIDER": "ollama" if _INTEGRATION else "fake",
    "RATE_LIMIT_ENABLED": "false",
    "COOKIE_SECURE": "false",
})

from fastapi.testclient import TestClient  # noqa: E402

from app.agents.llm import FakeLLM, set_llm  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.database.session import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.services import auth_service, settings_service  # noqa: E402

API = "/api/v1"
SEED_KB = Path(__file__).resolve().parents[1] / "app" / "seed_data" / "knowledge"


def pytest_sessionfinish(session, exitstatus):
    shutil.rmtree(_TMP, ignore_errors=True)


@pytest.fixture(scope="session")
def client():
    if not _INTEGRATION:
        set_llm(FakeLLM())
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def _fresh_fake_llm():
    """Every unit test starts with an available, deterministic fake model."""
    if not _INTEGRATION:
        set_llm(FakeLLM())
    settings_service.invalidate_cache()
    yield


def strong_password() -> str:
    return "Test-" + secrets.token_urlsafe(10) + "9a"


class Actor:
    def __init__(self, client: TestClient, user: dict, token: str, password: str):
        self.client, self.user, self.token, self.password = client, user, token, password

    @property
    def h(self) -> dict:
        return {"Authorization": f"Bearer {self.token}"}

    def get(self, path, **kw):
        return self.client.get(API + path, headers=self.h, **kw)

    def post(self, path, **kw):
        return self.client.post(API + path, headers=self.h, **kw)

    def patch(self, path, **kw):
        return self.client.patch(API + path, headers=self.h, **kw)

    def put(self, path, **kw):
        return self.client.put(API + path, headers=self.h, **kw)

    def delete(self, path, **kw):
        return self.client.delete(API + path, headers=self.h, **kw)


def register_customer(client: TestClient, name: str = "Test Customer") -> Actor:
    pw = strong_password()
    email = f"cust-{uuid.uuid4().hex[:10]}@example.com"
    r = client.post(f"{API}/auth/register", json={"email": email, "password": pw, "full_name": name})
    assert r.status_code == 201, r.text
    d = r.json()
    return Actor(client, d["user"], d["access_token"], pw)


def make_staff(client: TestClient, role: str = "agent") -> Actor:
    pw = strong_password()
    email = f"{role}-{uuid.uuid4().hex[:10]}@example.com"
    db = SessionLocal()
    try:
        auth_service.create_user(db, email=email, password=pw, full_name=f"Test {role.title()}", role=role)
        db.commit()
    finally:
        db.close()
    r = client.post(f"{API}/auth/login", json={"email": email, "password": pw})
    assert r.status_code == 200, r.text
    return Actor(client, r.json()["user"], r.json()["access_token"], pw)


@pytest.fixture
def customer(client) -> Actor:
    return register_customer(client)


@pytest.fixture
def other_customer(client) -> Actor:
    return register_customer(client, "Other Customer")


@pytest.fixture
def agent(client) -> Actor:
    return make_staff(client, "agent")


@pytest.fixture
def admin(client) -> Actor:
    return make_staff(client, "admin")


@pytest.fixture(scope="session")
def knowledge(client):
    """Upload the seed knowledge base once (fake embeddings in unit tests)."""
    admin_actor = make_staff(client, "admin")
    ids = []
    for path in sorted(SEED_KB.iterdir()):
        r = admin_actor.post("/knowledge/upload", files={"file": (path.name, path.read_bytes())})
        if r.status_code == 202:
            ids.append(r.json()["id"])
        else:
            assert r.status_code == 409, r.text  # already uploaded in this session
    return ids


def chat(actor: Actor, message: str, conversation_id: int | None = None) -> dict:
    r = actor.post("/chat/messages", json={"message": message, "conversation_id": conversation_id})
    assert r.status_code == 200, r.text
    return r.json()


def orders_of(actor: Actor, status: str | None = None) -> list[dict]:
    r = actor.get("/orders", params={"status": status} if status else {"page_size": 50})
    assert r.status_code == 200
    return r.json()["items"]


__all__ = ["API", "Actor", "chat", "orders_of", "register_customer", "make_staff", "get_settings"]

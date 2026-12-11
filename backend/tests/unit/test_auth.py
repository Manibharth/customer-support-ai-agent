from __future__ import annotations

import uuid

from tests.conftest import API, register_customer, strong_password


def test_register_creates_customer_with_demo_orders(client):
    actor = register_customer(client)
    assert actor.user["role"] == "customer"
    assert actor.user["customer"]["customer_number"].startswith("CUS-")
    me = actor.get("/auth/me")
    assert me.status_code == 200 and me.json()["email"] == actor.user["email"]
    orders = actor.get("/orders").json()
    assert orders["total"] == 5 and all(o["is_demo"] for o in orders["items"])


def test_register_rejects_duplicate_and_weak_passwords(client):
    actor = register_customer(client)
    dup = client.post(f"{API}/auth/register", json={"email": actor.user["email"], "password": strong_password(), "full_name": "Dup"})
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "email_taken"
    weak = client.post(f"{API}/auth/register", json={"email": f"w{uuid.uuid4().hex[:6]}@example.com", "password": "password", "full_name": "Weak"})
    assert weak.status_code == 422
    bad_email = client.post(f"{API}/auth/register", json={"email": "not-an-email", "password": strong_password(), "full_name": "X Y"})
    assert bad_email.status_code == 422


def test_login_success_and_failure(client):
    actor = register_customer(client)
    ok = client.post(f"{API}/auth/login", json={"email": actor.user["email"], "password": actor.password})
    assert ok.status_code == 200 and ok.json()["token_type"] == "bearer"
    assert "refresh_token" in ok.cookies and "csrf_token" in ok.cookies
    bad = client.post(f"{API}/auth/login", json={"email": actor.user["email"], "password": "Wrong-password-1"})
    assert bad.status_code == 401 and bad.json()["error"]["code"] == "invalid_credentials"
    unknown = client.post(f"{API}/auth/login", json={"email": "nobody@example.com", "password": "Whatever-123"})
    assert unknown.status_code == 401 and unknown.json()["error"]["code"] == "invalid_credentials"


def test_account_lockout_after_repeated_failures(client):
    actor = register_customer(client)
    for _ in range(5):
        client.post(f"{API}/auth/login", json={"email": actor.user["email"], "password": "Wrong-password-1"})
    locked = client.post(f"{API}/auth/login", json={"email": actor.user["email"], "password": actor.password})
    assert locked.status_code == 401 and locked.json()["error"]["code"] == "account_locked"


def test_protected_endpoints_require_valid_token(client):
    assert client.get(f"{API}/auth/me").status_code == 401
    r = client.get(f"{API}/auth/me", headers={"Authorization": "Bearer not-a-jwt"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "invalid_token"


def test_refresh_rotation_csrf_and_reuse_detection(client):
    actor = register_customer(client)
    login = client.post(f"{API}/auth/login", params={"body_tokens": True},
                        json={"email": actor.user["email"], "password": actor.password})
    first_refresh = login.json()["refresh_token"]
    csrf = client.cookies.get("csrf_token")

    # Cookie-based refresh requires the double-submit CSRF header.
    assert client.post(f"{API}/auth/refresh").status_code == 403
    rotated = client.post(f"{API}/auth/refresh", headers={"X-CSRF-Token": csrf})
    assert rotated.status_code == 200 and rotated.json()["access_token"]

    # Body-token clients: rotating returns a new token; replaying the old one is rejected.
    body = client.post(f"{API}/auth/refresh", json={"refresh_token": first_refresh})
    assert body.status_code == 401  # first_refresh was rotated by the cookie call above

    from app.core.security import hash_token, utcnow
    from app.database.session import SessionLocal
    from app.models import RefreshToken

    db = SessionLocal()
    tok = db.query(RefreshToken).filter_by(token_hash=hash_token(first_refresh)).one()
    tok.revoked_at = utcnow().replace(year=utcnow().year - 1)  # outside the multi-tab grace window
    db.commit()
    family = tok.family_id
    db.close()
    reuse = client.post(f"{API}/auth/refresh", json={"refresh_token": first_refresh})
    assert reuse.status_code == 401 and reuse.json()["error"]["code"] == "refresh_token_reused"
    db = SessionLocal()
    assert all(t.revoked_at is not None for t in db.query(RefreshToken).filter_by(family_id=family))
    db.close()


def test_logout_revokes_refresh_token(client):
    actor = register_customer(client)
    login = client.post(f"{API}/auth/login", params={"body_tokens": True},
                        json={"email": actor.user["email"], "password": actor.password})
    rt = login.json()["refresh_token"]
    assert client.post(f"{API}/auth/logout", json={"refresh_token": rt}).status_code == 204
    assert client.post(f"{API}/auth/refresh", json={"refresh_token": rt}).status_code == 401


def test_profile_update_and_password_change(client):
    actor = register_customer(client)
    r = actor.patch("/auth/me", json={"full_name": "Renamed User", "city": "Paris", "phone": "+33 1 23 45 67"})
    assert r.status_code == 200 and r.json()["full_name"] == "Renamed User" and r.json()["customer"]["city"] == "Paris"
    assert actor.patch("/auth/me", json={"phone": "<script>"}).status_code == 422
    wrong = actor.post("/auth/change-password", json={"current_password": "nope-Nope-1", "new_password": strong_password()})
    assert wrong.status_code == 401
    new_pw = strong_password()
    assert actor.post("/auth/change-password", json={"current_password": actor.password, "new_password": new_pw}).status_code == 204
    assert client.post(f"{API}/auth/login", json={"email": actor.user["email"], "password": new_pw}).status_code == 200


def test_passwords_are_argon2_hashed(client):
    actor = register_customer(client)
    from app.database.session import SessionLocal
    from app.models import User

    db = SessionLocal()
    u = db.get(User, actor.user["id"])
    assert u.password_hash.startswith("$argon2id$") and actor.password not in u.password_hash
    db.close()


def test_oauth2_form_login_for_api_docs(client):
    """Swagger's Authorize dialog signs in through /auth/token with a form (username = e-mail)."""
    actor = register_customer(client)
    r = client.post(f"{API}/auth/token", data={"username": actor.user["email"], "password": actor.password})
    assert r.status_code == 200 and r.json()["token_type"] == "bearer"
    me = client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {r.json()['access_token']}"})
    assert me.status_code == 200 and me.json()["email"] == actor.user["email"]
    bad = client.post(f"{API}/auth/token", data={"username": actor.user["email"], "password": "Wrong-password-1"})
    assert bad.status_code == 401
    # Unauthenticated calls explain how to authenticate.
    msg = client.get(f"{API}/orders").json()["error"]["message"]
    assert "Authorize" in msg and "X-API-Key" in msg

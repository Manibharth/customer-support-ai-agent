"""Long-lived API keys: creation, hashing, scopes, expiry, revocation and privilege limits."""
from __future__ import annotations

from datetime import timedelta

from tests.conftest import API, make_staff, strong_password


def key_headers(key: str) -> dict:
    return {"X-API-Key": key}


def create_key(admin, **body) -> dict:
    r = admin.post("/admin/api-keys", json={"name": "Integration test key", **body})
    assert r.status_code == 201, r.text
    return r.json()


def test_create_returns_secret_once_and_stores_hash(admin):
    d = create_key(admin)
    assert d["key"].startswith("csa_") and len(d["key"]) > 40
    assert d["key_preview"].endswith("…") and d["key"] not in d["key_preview"]
    assert d["scopes"] == ["read"] and d["status"] == "active" and d["expires_at"]
    listed = admin.get("/admin/api-keys").json()["items"]
    assert d["key"] not in str(listed)  # never returned again

    from app.database.session import SessionLocal
    from app.models import ApiKey

    db = SessionLocal()
    row = db.get(ApiKey, d["id"])
    assert row.key_hash != d["key"] and len(row.key_hash) == 64
    db.close()


def test_key_authenticates_as_owner_and_tracks_usage(client, admin, customer):
    d = create_key(admin, user_id=customer.user["id"], access="read_write")
    me = client.get(f"{API}/auth/me", headers=key_headers(d["key"]))
    assert me.status_code == 200 and me.json()["id"] == customer.user["id"]
    # Same data scope as the owner: their orders only, no admin access.
    orders = client.get(f"{API}/orders", headers=key_headers(d["key"])).json()
    assert orders["total"] == 5
    assert client.get(f"{API}/admin/dashboard", headers=key_headers(d["key"])).status_code == 403
    # read_write keys can perform writes (e.g. create a ticket).
    t = client.post(f"{API}/tickets", headers=key_headers(d["key"]),
                    json={"subject": "Created via API key", "description": "Integration created this ticket."})
    assert t.status_code == 201
    used = [k for k in admin.get("/admin/api-keys").json()["items"] if k["id"] == d["id"]][0]
    assert used["last_used_at"] is not None


def test_read_only_key_cannot_write(client, admin, customer):
    d = create_key(admin, user_id=customer.user["id"], access="read")
    assert client.get(f"{API}/tickets", headers=key_headers(d["key"])).status_code == 200
    r = client.post(f"{API}/tickets", headers=key_headers(d["key"]),
                    json={"subject": "Should fail", "description": "Read-only keys cannot write."})
    assert r.status_code == 403 and r.json()["error"]["code"] == "insufficient_scope"


def test_invalid_revoked_expired_and_disabled_keys_are_rejected(client, admin):
    for bad in ("nope", "csa_" + "x" * 43, "Bearer something"):
        r = client.get(f"{API}/auth/me", headers=key_headers(bad))
        assert r.status_code == 401 and r.json()["error"]["code"] == "invalid_api_key"

    owner = make_staff(client, "agent")
    revoked = create_key(admin, user_id=owner.user["id"])
    assert admin.delete(f"/admin/api-keys/{revoked['id']}").status_code == 400  # needs confirm
    assert admin.delete(f"/admin/api-keys/{revoked['id']}", params={"confirm": True}).json()["status"] == "revoked"
    assert client.get(f"{API}/auth/me", headers=key_headers(revoked["key"])).status_code == 401

    expiring = create_key(admin, user_id=owner.user["id"], expires_in_days=1)
    from app.core.security import utcnow
    from app.database.session import SessionLocal
    from app.models import ApiKey

    db = SessionLocal()
    db.get(ApiKey, expiring["id"]).expires_at = utcnow() - timedelta(minutes=1)
    db.commit()
    db.close()
    assert client.get(f"{API}/auth/me", headers=key_headers(expiring["key"])).status_code == 401

    live = create_key(admin, user_id=owner.user["id"], expires_in_days=None)
    assert live["expires_at"] is None
    assert client.get(f"{API}/auth/me", headers=key_headers(live["key"])).status_code == 200
    admin.patch(f"/admin/users/{owner.user['id']}", json={"is_active": False, "confirm": True})
    assert client.get(f"{API}/auth/me", headers=key_headers(live["key"])).status_code == 401


def test_keys_cannot_perform_sensitive_account_actions(client, admin):
    owner = make_staff(client, "admin")
    k = create_key(admin, user_id=owner.user["id"], access="read_write")["key"]
    h = key_headers(k)
    # A leaked key must not be able to persist access or escalate.
    assert client.post(f"{API}/admin/api-keys", headers=h, json={"name": "evil"}).json()["error"]["code"] == "api_key_not_allowed"
    assert client.get(f"{API}/admin/api-keys", headers=h).status_code == 403
    assert client.post(f"{API}/auth/change-password", headers=h,
                       json={"current_password": owner.password, "new_password": strong_password()}).status_code == 403
    assert client.patch(f"{API}/auth/me", headers=h, json={"full_name": "Hijacked"}).status_code == 403
    assert client.patch(f"{API}/admin/settings", headers=h, json={"changes": {"rag.top_k": 3}}).status_code == 403
    assert client.post(f"{API}/admin/users", headers=h, json={"email": "x9@example.com", "full_name": "X",
                                                               "password": strong_password(), "role": "admin"}).status_code == 403
    # ...but normal admin reads still work with the key.
    assert client.get(f"{API}/admin/dashboard", headers=h).status_code == 200


def test_only_admins_manage_keys(customer, agent):
    assert customer.post("/admin/api-keys", json={"name": "mine"}).status_code == 403
    assert agent.post("/admin/api-keys", json={"name": "mine"}).status_code == 403
    assert agent.get("/admin/api-keys").status_code == 403


def test_key_creation_validation_and_audit(admin):
    assert admin.post("/admin/api-keys", json={"name": "x"}).status_code == 422
    assert admin.post("/admin/api-keys", json={"name": "ok name", "access": "superuser"}).status_code == 422
    assert admin.post("/admin/api-keys", json={"name": "ok name", "user_id": 999999}).status_code == 404
    assert admin.post("/admin/api-keys", json={"name": "ok name", "expires_in_days": 5000}).status_code == 422
    d = create_key(admin)
    audit = admin.get("/admin/logs", params={"type": "audit", "q": "api_key"}).json()["items"]
    actions = {a["action"] for a in audit}
    assert "api_key.create" in actions
    assert d["key"] not in str(audit)


def test_active_key_limit_per_user(client, admin):
    owner = make_staff(client, "agent")
    for i in range(10):
        create_key(admin, user_id=owner.user["id"], name=f"key {i}")
    r = admin.post("/admin/api-keys", json={"name": "one too many", "user_id": owner.user["id"]})
    assert r.status_code == 400 and r.json()["error"]["code"] == "too_many_keys"

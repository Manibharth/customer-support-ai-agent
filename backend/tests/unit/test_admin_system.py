"""Admin analytics, settings, users, logs, system endpoints and persistence."""
from __future__ import annotations

from tests.conftest import chat, make_staff


def test_health_ready_models(client):
    assert client.get("/api/v1/health").json()["status"] == "ok"
    ready = client.get("/api/v1/ready").json()
    assert ready["checks"]["database"]["ok"] and ready["ai_available"] is True
    assert client.get("/api/v1/models").json()["available"] is True
    assert client.get("/openapi.json").status_code == 200


def test_security_headers(client):
    r = client.get("/api/v1/health")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert "x-request-id" in r.headers


def test_dashboard_metrics_reflect_database(admin, customer):
    before = admin.get("/admin/dashboard").json()["totals"]
    chat(customer, "Hello")
    customer.post("/tickets", json={"subject": "Metric ticket", "description": "Counting tickets for metrics."})
    after = admin.get("/admin/dashboard").json()
    t = after["totals"]
    assert t["total_conversations"] == before["total_conversations"] + 1
    assert t["open_tickets"] == before["open_tickets"] + 1
    assert t["total_customers"] >= before["total_customers"]
    assert len(after["daily_volume"]) == 30
    assert sum(p["count"] for p in after["ticket_priority"]) >= 1


def test_analytics_and_date_filters(admin):
    d = admin.get("/admin/analytics", params={"start": "2026-01-01", "end": "2026-01-07"}).json()
    assert len(d["daily_volume"]) == 7
    for key in ("agent_performance", "knowledge", "intents", "sentiment"):
        assert key in d


def test_csv_export(admin, customer):
    customer.post("/tickets", json={"subject": "=HYPERLINK(evil)", "description": "CSV injection attempt here."})
    r = admin.get("/admin/reports/export", params={"report": "tickets"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    lines = r.text.splitlines()
    assert lines[0].startswith("ticket_number,subject")
    assert any("'=HYPERLINK(evil)" in line for line in lines)  # formula injection neutralised
    for rep in ("conversations", "daily_volume", "agent_performance", "feedback"):
        assert admin.get("/admin/reports/export", params={"report": rep}).status_code == 200


def test_settings_validation(admin):
    assert admin.patch("/admin/settings", json={"changes": {"rag.top_k": 99}}).status_code == 400
    assert admin.patch("/admin/settings", json={"changes": {"nope.key": 1}}).status_code == 400
    assert admin.patch("/admin/settings", json={"changes": {"ai.temperature": "hot"}}).status_code == 400
    ok = admin.patch("/admin/settings", json={"changes": {"rag.top_k": 5}})
    assert ok.status_code == 200 and ok.json()["applied"] == {"rag.top_k": 5}
    admin.patch("/admin/settings", json={"changes": {"rag.top_k": 4}})


def test_user_role_management(admin, client):
    staff = make_staff(client, "agent")
    assert admin.patch(f"/admin/users/{staff.user['id']}", json={"role": "admin"}).status_code == 400  # confirm
    r = admin.patch(f"/admin/users/{staff.user['id']}", json={"role": "admin", "confirm": True})
    assert r.status_code == 200 and r.json()["role"] == "admin"
    assert admin.patch(f"/admin/users/{admin.user['id']}", json={"is_active": False, "confirm": True}).status_code == 403
    off = admin.patch(f"/admin/users/{staff.user['id']}", json={"is_active": False, "confirm": True})
    assert off.json()["is_active"] is False
    assert staff.get("/auth/me").status_code == 401  # deactivated accounts lose access immediately
    created = admin.post("/admin/users", json={"email": "new.agent.x1@example.com", "full_name": "New Agent", "password": "Str0ng-Passw0rd!", "role": "agent"})
    assert created.status_code == 201 and created.json()["role"] == "agent"


def test_logs_and_agents_endpoints(admin, customer):
    chat(customer, "Where is my order?")
    audit = admin.get("/admin/logs", params={"type": "audit"}).json()
    assert audit["total"] > 0
    agent_logs = admin.get("/admin/logs", params={"type": "agent", "q": "order"}).json()
    assert agent_logs["total"] > 0
    # Logs are redacted: no raw passwords anywhere.
    assert customer.password not in str(audit)
    agents = admin.get("/admin/agents").json()
    assert {a["name"] for a in agents["agents"]} >= {"supervisor", "faq", "order", "billing", "refund", "technical",
                                                     "sentiment", "ticket", "escalation", "validation"}
    assert len(agents["tools"]) == 13


def test_ticket_assignment_and_comments(admin, agent, customer):
    t = customer.post("/tickets", json={"subject": "Assign me", "description": "Please assign this ticket."}).json()
    r = admin.post(f"/tickets/{t['id']}/assign", json={"assignee_id": agent.user["id"]})
    assert r.status_code == 200 and r.json()["assignee"]["id"] == agent.user["id"] and r.json()["status"] == "in_progress"
    assert admin.post(f"/tickets/{t['id']}/assign", json={"assignee_id": customer.user["id"]}).status_code == 400
    agent.post(f"/tickets/{t['id']}/comments", json={"body": "Working on it"})
    detail = admin.get(f"/tickets/{t['id']}").json()
    assert detail["first_response_at"] and detail["assignments"]
    mine = agent.get("/tickets", params={"assigned_to": "me"}).json()["items"]
    assert t["id"] in [x["id"] for x in mine]


def test_rate_limiting(client):
    from app.core.config import get_settings

    s = get_settings()
    s.rate_limit_enabled, old = True, s.rate_limit_auth_per_minute
    s.rate_limit_auth_per_minute = 3
    try:
        codes = [client.post("/api/v1/auth/login", json={"email": "rl@example.com", "password": "Whatever-123"}).status_code for _ in range(5)]
        assert codes[-1] == 429 and 401 in codes
    finally:
        s.rate_limit_enabled, s.rate_limit_auth_per_minute = False, old


def test_data_persists_across_restart(customer):
    """Close every connection and start a fresh app instance: data is still there."""
    from fastapi.testclient import TestClient

    from app.database.session import reset_engine
    from app.main import create_app

    cid = chat(customer, "Persist me please")["conversation"]["id"]
    reset_engine()
    with TestClient(create_app()) as fresh:
        r = fresh.get(f"/api/v1/conversations/{cid}", headers=customer.h)
        assert r.status_code == 200 and r.json()["messages"][0]["content"] == "Persist me please"


def test_branding_palette_setting(client, admin, agent):
    """The site-wide colour palette (from the colour-combos guide) is public and admin-controlled."""
    r = client.get("/api/v1/branding")
    assert r.status_code == 200 and r.json()["brand_palette"] == "dark-tech-violet"
    assert agent.patch("/admin/settings", json={"changes": {"app.brand_palette": "sage-sand"}}).status_code == 403
    bad = admin.patch("/admin/settings", json={"changes": {"app.brand_palette": "neon-rainbow"}})
    assert bad.status_code == 400
    ok = admin.patch("/admin/settings", json={"changes": {"app.brand_palette": "navy-champagne"}})
    assert ok.status_code == 200
    assert client.get("/api/v1/branding").json()["brand_palette"] == "navy-champagne"
    admin.patch("/admin/settings", json={"changes": {"app.brand_palette": "dark-tech-violet"}})


def test_session_refresh_has_its_own_rate_limit(client):
    """Page reloads refresh the session; they must not exhaust the login brute-force limit (and log users out)."""
    from app.core.config import get_settings
    from tests.conftest import register_customer

    s = get_settings()
    old = (s.rate_limit_enabled, s.rate_limit_auth_per_minute, s.rate_limit_refresh_per_minute)
    actor = register_customer(client)
    login = client.post("/api/v1/auth/login", json={"email": actor.user["email"], "password": actor.password})
    assert login.status_code == 200
    s.rate_limit_enabled, s.rate_limit_auth_per_minute, s.rate_limit_refresh_per_minute = True, 3, 50
    try:
        codes = []
        for _ in range(10):  # well above the 3/min login limit
            r = client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": client.cookies.get("csrf_token")})
            codes.append(r.status_code)
        assert codes == [200] * 10
    finally:
        s.rate_limit_enabled, s.rate_limit_auth_per_minute, s.rate_limit_refresh_per_minute = old

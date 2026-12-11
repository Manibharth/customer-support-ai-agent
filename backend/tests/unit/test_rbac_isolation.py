"""Role-based access control and customer data isolation."""
from __future__ import annotations

from tests.conftest import chat, orders_of


def test_customer_cannot_access_admin(customer):
    for path in ("/admin/dashboard", "/admin/analytics", "/admin/customers", "/admin/agents", "/admin/inbox", "/admin/staff"):
        r = customer.get(path)
        assert r.status_code == 403, path
    assert customer.get("/admin/logs").status_code == 403
    assert customer.patch("/admin/settings", json={"changes": {"rag.top_k": 3}}).status_code == 403
    assert customer.post("/knowledge/upload", files={"file": ("a.md", b"# hi")}).status_code == 403


def test_agent_permissions_are_limited(agent):
    assert agent.get("/admin/dashboard").status_code == 200
    assert agent.get("/admin/inbox").status_code == 200
    # Administrator-only areas
    assert agent.get("/admin/logs").status_code == 403
    assert agent.get("/admin/users").status_code == 403
    assert agent.patch("/admin/settings", json={"changes": {"rag.top_k": 3}}).status_code == 403
    assert agent.post("/knowledge/upload", files={"file": ("a.md", b"# hi")}).status_code == 403


def test_admin_has_full_access(admin):
    for path in ("/admin/dashboard", "/admin/logs", "/admin/users", "/admin/settings", "/admin/agents"):
        assert admin.get(path).status_code == 200, path


def test_orders_are_isolated(customer, other_customer):
    mine = orders_of(customer)
    theirs = orders_of(other_customer)
    assert {o["id"] for o in mine}.isdisjoint({o["id"] for o in theirs})
    # Direct access to someone else's order looks exactly like a missing order.
    r = customer.get(f"/orders/{theirs[0]['id']}")
    assert r.status_code == 404
    assert customer.get("/orders", params={"q": theirs[0]["order_number"]}).json()["total"] == 0
    invoices = customer.get("/invoices").json()["items"]
    assert all(i["order_id"] in {o["id"] for o in mine} for i in invoices)


def test_conversations_and_tickets_are_isolated(customer, other_customer):
    conv = chat(other_customer, "Hello")["conversation"]
    assert customer.get(f"/conversations/{conv['id']}").status_code == 404
    assert customer.delete(f"/conversations/{conv['id']}", params={"confirm": True}).status_code == 404
    assert conv["id"] not in [c["id"] for c in customer.get("/conversations").json()["items"]]
    # Posting into someone else's conversation is refused.
    r = customer.post("/chat/messages", json={"message": "hi", "conversation_id": conv["id"]})
    assert r.status_code == 404

    t = other_customer.post("/tickets", json={"subject": "Private issue", "description": "Something private happened here."}).json()
    assert customer.get(f"/tickets/{t['id']}").status_code == 404
    assert customer.patch(f"/tickets/{t['id']}", json={"status": "closed"}).status_code == 404
    assert customer.post(f"/tickets/{t['id']}/comments", json={"body": "hi"}).status_code == 404
    assert all(x["id"] != t["id"] for x in customer.get("/tickets").json()["items"])


def test_global_search_is_scoped(customer, other_customer):
    theirs = orders_of(other_customer)[0]["order_number"]
    res = customer.get("/search", params={"q": theirs}).json()["results"]
    assert not any(theirs in r["title"] for r in res)


def test_customer_cannot_post_internal_notes_or_assign(customer, agent):
    t = customer.post("/tickets", json={"subject": "Need help", "description": "The keyboard stopped working."}).json()
    assert customer.post(f"/tickets/{t['id']}/comments", json={"body": "x", "is_internal": True}).status_code == 403
    assert customer.post(f"/tickets/{t['id']}/assign", json={"assignee_id": agent.user["id"]}).status_code == 403
    assert customer.patch(f"/tickets/{t['id']}", json={"priority": "urgent"}).status_code == 403
    assert customer.patch(f"/tickets/{t['id']}", json={"status": "resolved"}).status_code == 403
    assert customer.patch(f"/tickets/{t['id']}", json={"status": "closed"}).status_code == 200


def test_internal_notes_hidden_from_customer(customer, agent):
    t = customer.post("/tickets", json={"subject": "Billing question", "description": "Why was I charged twice?"}).json()
    agent.post(f"/tickets/{t['id']}/comments", json={"body": "Customer seems legit", "is_internal": True})
    agent.post(f"/tickets/{t['id']}/comments", json={"body": "We are checking this for you."})
    seen = customer.get(f"/tickets/{t['id']}").json()["comments"]
    assert [c["body"] for c in seen] == ["We are checking this for you."]
    staff_view = agent.get(f"/tickets/{t['id']}").json()["comments"]
    assert len(staff_view) == 2

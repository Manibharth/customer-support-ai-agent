"""Backend behaviour behind the buttons added in the button audit:
forgot/reset password, notification preferences, stop/rename/clear/download chat,
staff escalation, write/edit knowledge articles and the AI connection test."""
from __future__ import annotations

import asyncio
import re

from app.core.config import get_settings
from app.services.mailer import outbox_path
from tests.conftest import API, chat, register_customer, strong_password


# --- Forgot / reset password ------------------------------------------------------------------------
def test_forgot_password_is_generic_and_writes_outbox(client, customer, admin):
    unknown = client.post(f"{API}/auth/forgot-password", json={"email": "nobody-here@example.com"})
    known = client.post(f"{API}/auth/forgot-password", json={"email": customer.user["email"]})
    assert unknown.status_code == known.status_code == 202
    assert unknown.json() == known.json()  # no account enumeration
    outbox = outbox_path().read_text()
    assert customer.user["email"] in outbox and "/reset-password?token=" in outbox
    assert "nobody-here@example.com" not in outbox
    notes = admin.get("/notifications").json()["items"]
    assert any(n["type"] == "password_reset_requested" for n in notes)


def test_reset_password_with_admin_link(client, admin, customer):
    assert customer.post(f"/admin/users/{customer.user['id']}/reset-link").status_code == 403
    r = admin.post(f"/admin/users/{customer.user['id']}/reset-link")
    assert r.status_code == 200
    token = re.search(r"token=([\w-]+)", r.json()["reset_url"]).group(1)
    assert client.post(f"{API}/auth/reset-password", json={"token": token, "new_password": "weak"}).status_code == 422
    new_pw = strong_password()
    assert client.post(f"{API}/auth/reset-password", json={"token": token, "new_password": new_pw}).status_code == 204
    assert client.post(f"{API}/auth/login", json={"email": customer.user["email"], "password": customer.password}).status_code == 401
    assert client.post(f"{API}/auth/login", json={"email": customer.user["email"], "password": new_pw}).status_code == 200
    again = client.post(f"{API}/auth/reset-password", json={"token": token, "new_password": strong_password()})
    assert again.status_code == 400 and again.json()["error"]["code"] == "invalid_reset_token"  # one-time use
    bogus = client.post(f"{API}/auth/reset-password", json={"token": "x" * 43, "new_password": strong_password()})
    assert bogus.status_code == 400


def test_reset_link_is_single_active_and_expires(client, admin, customer):
    first = re.search(r"token=([\w-]+)", admin.post(f"/admin/users/{customer.user['id']}/reset-link").json()["reset_url"]).group(1)
    second = re.search(r"token=([\w-]+)", admin.post(f"/admin/users/{customer.user['id']}/reset-link").json()["reset_url"]).group(1)
    assert client.post(f"{API}/auth/reset-password", json={"token": first, "new_password": strong_password()}).status_code == 400
    from app.core.security import hash_token, utcnow
    from app.database.session import SessionLocal
    from app.models import PasswordResetToken

    db = SessionLocal()
    tok = db.query(PasswordResetToken).filter_by(token_hash=hash_token(second)).one()
    tok.expires_at = utcnow().replace(year=2000)
    db.commit()
    db.close()
    assert client.post(f"{API}/auth/reset-password", json={"token": second, "new_password": strong_password()}).status_code == 400


# --- Notification preferences ------------------------------------------------------------------------
def test_notification_preferences_mute_notifications(customer, agent):
    prefs = customer.get("/auth/me/notification-preferences").json()["preferences"]
    types = {p["type"] for p in prefs}
    assert "ticket_reply" in types and "refund_requested" not in types  # staff-only types hidden from customers
    assert customer.patch("/auth/me/notification-preferences", json={"prefs": {"bogus": False}}).status_code == 400
    r = customer.patch("/auth/me/notification-preferences", json={"prefs": {"ticket_reply": False}})
    assert next(p for p in r.json()["preferences"] if p["type"] == "ticket_reply")["enabled"] is False
    t = customer.post("/tickets", json={"subject": "Muted replies", "description": "Testing notification preferences."}).json()
    before = customer.get("/notifications/unread-count").json()["unread"]
    agent.post(f"/tickets/{t['id']}/comments", json={"body": "A reply you muted"})
    assert customer.get("/notifications/unread-count").json()["unread"] == before


# --- Chat: stop, rename, clear, download --------------------------------------------------------------
def test_rename_clear_and_export_conversation(customer, other_customer):
    d = chat(customer, "Hello there")
    cid = d["conversation"]["id"]
    assert customer.patch(f"/conversations/{cid}", json={"title": "  My   renamed chat "}).json()["title"] == "My renamed chat"
    assert other_customer.patch(f"/conversations/{cid}", json={"title": "hijack"}).status_code == 404
    md = customer.get(f"/conversations/{cid}/export", params={"format": "md"})
    assert md.status_code == 200 and md.headers["content-disposition"].endswith('.md"')
    assert "# My renamed chat" in md.text and "Hello there" in md.text
    js = customer.get(f"/conversations/{cid}/export", params={"format": "json"}).json()
    assert js["conversation"]["id"] == cid and len(js["messages"]) == 2
    assert other_customer.get(f"/conversations/{cid}/export").status_code == 404
    assert customer.delete(f"/conversations/{cid}/messages").status_code == 400  # needs confirm
    cleared = customer.delete(f"/conversations/{cid}/messages", params={"confirm": True}).json()
    assert cleared["message_count"] == 0
    assert customer.get(f"/conversations/{cid}").json()["messages"] == []


def test_stop_endpoint_permissions(customer, other_customer):
    cid = chat(customer, "Hi")["conversation"]["id"]
    assert customer.post("/chat/stop", json={"conversation_id": cid}).json() == {"stopped": False}  # nothing running
    assert other_customer.post("/chat/stop", json={"conversation_id": cid}).status_code == 404


def test_stop_generation_cancels_running_answer(client, customer):
    from app.agents.llm import FakeLLM, set_llm
    from app.database.session import SessionLocal
    from app.models import Message
    from app.services import chat_service

    class SlowLLM(FakeLLM):
        async def chat_stream(self, messages, **kw):
            for _ in range(200):
                await asyncio.sleep(0.05)
                yield "slow "

    cid = chat(customer, "Hi")["conversation"]["id"]
    set_llm(SlowLLM())

    async def scenario():
        task = asyncio.create_task(chat_service.respond(customer.user["id"],
                                                        chat_service.ChatRequest(message="Where is my order?", conversation_id=cid)))
        for _ in range(100):
            await asyncio.sleep(0.05)
            if chat_service.cancel_generation(cid):
                break
        return await task

    result = asyncio.run(scenario())
    assert result["message"]["content"] == chat_service.STOPPED_TEXT
    assert result["message"]["meta"]["stopped"] is True
    db = SessionLocal()
    last = db.query(Message).filter_by(conversation_id=cid).order_by(Message.id.desc()).first()
    assert last.content == chat_service.STOPPED_TEXT and "slow" not in last.content
    db.close()


# --- Tickets: staff escalation -------------------------------------------------------------------------
def test_staff_can_escalate_customer_cannot(customer, agent):
    t = customer.post("/tickets", json={"subject": "Needs escalation", "description": "Please escalate this one.", "priority": "low"}).json()
    assert customer.patch(f"/tickets/{t['id']}", json={"is_escalated": True}).status_code == 403
    r = agent.patch(f"/tickets/{t['id']}", json={"is_escalated": True})
    assert r.status_code == 200
    d = r.json()
    assert d["is_escalated"] is True and d["priority"] == "high" and d["assignee"] is not None
    assert agent.patch(f"/tickets/{t['id']}", json={"is_escalated": False}).json()["is_escalated"] is False


# --- Knowledge base: write and edit articles -------------------------------------------------------------
def test_write_and_edit_knowledge_article(admin, customer):
    body = {"title": "Holiday Opening Hours", "content": "Our support desk closes on 25 December for the zebra parade.",
            "category": "faq"}
    assert customer.post("/knowledge/articles", json=body).status_code == 403
    r = admin.post("/knowledge/articles", json=body)
    assert r.status_code == 202
    doc_id = r.json()["id"]
    assert admin.get(f"/knowledge/documents/{doc_id}").json()["status"] == "indexed"
    hits = customer.post("/knowledge/search", json={"query": "zebra parade holiday"}).json()["results"]
    assert hits and hits[0]["title"] == "Holiday Opening Hours"
    upd = admin.put(f"/knowledge/documents/{doc_id}/content",
                    json={"content": "# Holiday Opening Hours\n\nWe now close on 26 December for the giraffe festival."})
    assert upd.status_code == 202
    chunks = admin.get(f"/knowledge/documents/{doc_id}").json()["chunks"]
    assert "giraffe festival" in chunks[0]["content"] and "zebra" not in chunks[0]["content"]
    dup = admin.post("/knowledge/articles", json={**body, "content": "# Holiday Opening Hours\n\nWe now close on 26 December for the giraffe festival."})
    assert dup.status_code == 409


# --- AI connection test -------------------------------------------------------------------------------
def test_ai_connection_test_button(agent, customer):
    from app.agents.llm import FakeLLM, set_llm

    assert customer.post("/admin/ai/test").status_code == 403
    ok = agent.post("/admin/ai/test").json()
    assert ok["ok"] is True and ok["chat"]["ok"] and ok["embeddings"]["dimensions"] == FakeLLM.DIM
    set_llm(FakeLLM(available=False))
    down = agent.post("/admin/ai/test").json()
    assert down["ok"] is False and down["chat"]["ok"] is False and "error" in down["chat"]


def test_register_then_forgot_flow_end_to_end(client):
    actor = register_customer(client)
    client.post(f"{API}/auth/forgot-password", json={"email": actor.user["email"]})
    link = re.findall(r"/reset-password\?token=([\w-]+)", outbox_path().read_text())[-1]
    new_pw = strong_password()
    assert client.post(f"{API}/auth/reset-password", json={"token": link, "new_password": new_pw}).status_code == 204
    assert client.post(f"{API}/auth/login", json={"email": actor.user["email"], "password": new_pw}).status_code == 200
    assert get_settings().public_app_url.startswith("http")


def test_raw_article_content_for_editor(admin, customer):
    r = admin.post("/knowledge/articles", json={"title": "Raw Content Check", "content": "Plain text body about walrus logistics.", "category": "faq"})
    doc_id = r.json()["id"]
    raw = admin.get(f"/knowledge/documents/{doc_id}/raw").json()
    assert raw["content"].startswith("# Raw Content Check") and "walrus logistics" in raw["content"]
    assert customer.get(f"/knowledge/documents/{doc_id}/raw").status_code == 403

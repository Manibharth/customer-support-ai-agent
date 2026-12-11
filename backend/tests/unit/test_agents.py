"""Agent routing, sentiment, validation and the full support workflows (tickets, escalation, refunds)."""
from __future__ import annotations

import pytest

from app.agents.classifier import analyze_sentiment, classify_rules
from app.agents.validator import validate_response
from tests.conftest import chat, orders_of


@pytest.mark.parametrize("text,intent", [
    ("Where is my order?", "order_status"),
    ("I want a refund", "refund"),
    ("My payment failed", "billing"),
    ("How do I reset my password?", "faq"),
    ("I want to speak to a human", "human"),
    ("My issue is not resolved", "ticket_create"),
    ("What is your return policy?", "faq"),
    ("Hello", "greeting"),
    ("My headphones won't connect over bluetooth", "technical"),
    ("What's the status of my ticket TCK-123456?", "ticket_status"),
    ("confirm refund ORD-123456", "refund_confirm"),
    ("Can you track ORD-555555 for me", "order_status"),
])
def test_rule_based_intent_routing(text, intent):
    assert classify_rules(text).intent == intent


def test_refund_confirmation_requires_order_number():
    assert classify_rules("yes confirm the refund").intent != "refund_confirm"


def test_sentiment_analysis():
    assert analyze_sentiment("Thanks, that was really helpful!")["label"] == "positive"
    neg = analyze_sentiment("This is ridiculous, still broken and nobody helps. Terrible!!!")
    assert neg["label"] == "negative" and neg["frustrated"] is True
    assert analyze_sentiment("Where is my order?")["label"] == "neutral"


def test_validator_blocks_unsupported_and_unauthorized_claims():
    final, rep = validate_response("Your order ORD-999999 ships tomorrow.", context_texts=["ORD-111111 shipped"],
                                   draft="Verified answer", agent="order", user_email="a@example.com")
    assert final == "Verified answer" and rep["action"] == "replaced_with_verified_answer"
    final, rep = validate_response("Good news, I have processed your refund!", context_texts=[""], draft="Draft",
                                   agent="refund", user_email=None)
    assert final == "Draft" and any(v["type"] == "unauthorized_action" for v in rep["violations"])
    final, rep = validate_response("Contact bob@evil.com about card 4111 1111 1111 1111", context_texts=[""],
                                   draft=None, agent="general", user_email="me@example.com")
    assert "bob@evil.com" not in final and "4111 1111 1111 1111" not in final


def test_validator_passes_grounded_answer():
    ctx = ['{"order_number": "ORD-123456", "total_amount": 129.0, "estimated_delivery": "2026-12-08T00:00:00"}']
    final, rep = validate_response("ORD-123456 costs $129.00 and arrives Dec 8.", context_texts=ctx, draft="d",
                                   agent="order", user_email=None)
    assert rep["passed"] and final.startswith("ORD-123456")


def test_unsupported_date_is_rejected():
    ctx = ['{"estimated_delivery": "2026-12-08T00:00:00"}']
    final, rep = validate_response("It will arrive on December 20.", context_texts=ctx, draft="draft", agent="order", user_email=None)
    assert final == "draft" and not rep["passed"]


def test_faq_answers_with_citations(customer, knowledge):
    m = chat(customer, "What is your return policy?")["message"]
    assert m["agent_name"] == "faq"
    assert m["citations"] and m["citations"][0]["title"] == "Refund And Return Policy"
    assert "30 days" in m["content"]


def test_faq_admits_uncertainty_and_offers_human(customer, knowledge):
    m = chat(customer, "Do you sell racing bicycles on Mars?")["message"]
    assert m["citations"] == []
    assert any(a["type"] == "request_human" for a in m["actions"])


def test_billing_agent_detects_failed_payment(customer, knowledge):
    m = chat(customer, "My payment failed")["message"]
    assert m["agent_name"] == "billing"
    assert "failed" in m["content"].lower()
    assert any(a["type"] == "request_human" for a in m["actions"])


def test_technical_agent_troubleshooting(customer, knowledge):
    m = chat(customer, "My Pulse speaker won't connect to wifi")["message"]
    assert m["agent_name"] == "technical"
    assert any(a["type"] == "create_ticket" for a in m["actions"])


def test_refund_eligibility_and_confirmation_flow(customer, admin):
    m = chat(customer, "I want a refund")["message"]
    assert m["agent_name"] == "refund"
    eligible = [a for a in m["actions"] if a["type"] == "confirm_refund"]
    assert len(eligible) == 1  # one recent delivered order; the 68-day-old one is outside the window
    assert "not eligible" in m["content"]
    on = eligible[0]["order_number"]

    # Nothing is created until the customer explicitly confirms.
    assert customer.get("/refunds").json()["total"] == 0
    done = chat(customer, f"Confirm refund {on}")["message"]
    assert "pending review" in done["content"]
    refunds = customer.get("/refunds").json()["items"]
    assert len(refunds) == 1 and refunds[0]["status"] == "pending" and refunds[0]["source"] == "chat"
    # A second request for the same order is refused.
    again = chat(customer, f"Confirm refund {on}")["message"]
    assert "couldn't submit" in again["content"].lower()
    # Staff decisions require explicit confirmation too.
    rid = refunds[0]["id"]
    assert admin.patch(f"/refunds/{rid}", json={"decision": "approved"}).status_code == 400
    assert customer.patch(f"/refunds/{rid}", json={"decision": "approved", "confirm": True}).status_code == 403
    ok = admin.patch(f"/refunds/{rid}", json={"decision": "approved", "confirm": True, "note": "Demo approval"})
    assert ok.status_code == 200 and ok.json()["status"] == "approved"


def test_refund_api_enforces_eligibility_and_confirmation(customer):
    delivered = sorted(orders_of(customer, "delivered"), key=lambda o: o["delivered_at"])
    old, recent = delivered[0], delivered[-1]
    no_confirm = customer.post("/refunds", json={"order_id": recent["id"], "reason": "Broken item"})
    assert no_confirm.status_code == 400 and no_confirm.json()["error"]["code"] == "confirmation_required"
    too_old = customer.post("/refunds", json={"order_id": old["id"], "reason": "Broken item", "confirm": True})
    assert too_old.status_code == 400 and too_old.json()["error"]["code"] == "not_eligible"
    shipped = orders_of(customer, "shipped")[0]
    assert customer.post("/refunds", json={"order_id": shipped["id"], "reason": "Changed mind", "confirm": True}).status_code == 400
    too_much = customer.post("/refunds", json={"order_id": recent["id"], "reason": "Broken", "amount": 999999, "confirm": True})
    assert too_much.status_code == 400
    ok = customer.post("/refunds", json={"order_id": recent["id"], "reason": "Arrived broken", "confirm": True})
    assert ok.status_code == 201 and ok.json()["status"] == "pending"


def test_unresolved_issue_creates_ticket(customer):
    d = chat(customer, "My speaker won't connect to wifi")
    cid = d["conversation"]["id"]
    m = chat(customer, "It's still not working, nothing helped!", cid)["message"]
    assert m["agent_name"] == "ticket"
    tickets = customer.get("/tickets").json()["items"]
    assert len(tickets) == 1
    t = tickets[0]
    assert t["ticket_number"] in m["content"] and t["conversation_id"] == cid
    assert t["category"] == "technical" and t["status"] == "open"
    status = chat(customer, "What's the status of my ticket?", cid)["message"]
    assert t["ticket_number"] in status["content"]


def test_human_escalation_assigns_agent_and_notifies(customer, agent):
    d = chat(customer, "My payment failed")
    cid = d["conversation"]["id"]
    m = chat(customer, "I want to speak to a human", cid)["message"]
    assert m["agent_name"] == "escalation"
    conv = customer.get(f"/conversations/{cid}").json()
    assert conv["status"] == "escalated" and conv["human_requested"] is True
    t = customer.get("/tickets").json()["items"][0]
    assert t["is_escalated"] and t["ticket_number"] in m["content"]
    assert t["assignee"] is not None
    assert "payment failed" in (t["ai_summary"] or "").lower()

    # The assigned staff member is notified; the waiting chat appears in the human inbox.
    from app.database.session import SessionLocal
    from app.models import Notification

    db = SessionLocal()
    assert db.query(Notification).filter_by(user_id=t["assignee"]["id"], type="ticket_assigned").count() >= 1
    db.close()
    inbox = agent.get("/admin/inbox").json()
    assert cid in [c["id"] for c in inbox["waiting_conversations"]]

    # Human agent replies inside the conversation and resolves the ticket.
    r = agent.post(f"/conversations/{cid}/agent-reply", json={"content": "Hi, I'm here to help.", "close": True})
    assert r.status_code == 200 and r.json()["role"] == "agent"
    msgs = customer.get(f"/conversations/{cid}").json()["messages"]
    assert msgs[-1]["content"] == "Hi, I'm here to help."
    assert agent.patch(f"/tickets/{t['id']}", json={"status": "resolved"}).json()["status"] == "resolved"
    assert customer.get(f"/tickets/{t['id']}").json()["resolved_at"]


def test_escalate_button_endpoint(customer):
    cid = chat(customer, "hello")["conversation"]["id"]
    r = customer.post("/chat/escalate", json={"conversation_id": cid})
    assert r.status_code == 200 and r.json()["escalation"]["ticket_number"].startswith("TCK-")


def test_llm_unavailable_falls_back_to_verified_templates(customer):
    from app.agents.llm import FakeLLM, set_llm

    set_llm(FakeLLM(available=False))
    m = chat(customer, "Where is my order?")["message"]
    assert m["agent_name"] == "order" and "ORD-" in m["content"]
    assert m["meta"]["llm_used"] is False
    ready = customer.client.get("/api/v1/ready").json()
    assert ready["status"] == "degraded" and ready["ai_available"] is False
    # Non-AI features keep working.
    assert customer.get("/tickets").status_code == 200


def test_disabled_agent_is_not_used(customer, admin):
    cur = admin.get("/admin/settings").json()["settings"]
    enabled = next(s for s in cur if s["key"] == "agents.enabled")["value"]
    assert admin.patch("/admin/settings", json={"changes": {"agents.enabled": {**enabled, "billing": False}}}).status_code == 200
    try:
        m = chat(customer, "My payment failed")["message"]
        assert m["agent_name"] != "billing"
    finally:
        admin.patch("/admin/settings", json={"changes": {"agents.enabled": {**enabled, "billing": True}}})
    bad = admin.patch("/admin/settings", json={"changes": {"agents.enabled": {**enabled, "validation": False}}})
    assert bad.status_code == 400

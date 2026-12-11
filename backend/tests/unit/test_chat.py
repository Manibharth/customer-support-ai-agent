"""Chat API, streaming, memory and persistence of messages."""
from __future__ import annotations

import json

from tests.conftest import chat, orders_of


def parse_sse(text: str) -> list[tuple[str, dict]]:
    events = []
    for block in text.split("\n\n"):
        ev, data = "message", None
        for line in block.splitlines():
            if line.startswith("event:"):
                ev = line[6:].strip()
            elif line.startswith("data:"):
                data = json.loads(line[5:].strip())
        if data is not None:
            events.append((ev, data))
    return events


def test_greeting_creates_conversation(customer):
    d = chat(customer, "Hello there!")
    assert d["message"]["role"] == "assistant"
    assert d["message"]["agent_name"] == "general"
    assert d["message"]["intent"] == "greeting"
    assert d["conversation"]["message_count"] == 2
    assert d["conversation"]["title"].startswith("Hello there")


def test_order_question_uses_real_orders(customer):
    d = chat(customer, "Where is my order?")
    m = d["message"]
    assert m["agent_name"] == "order" and m["intent"] == "order_status"
    shipped = [o for o in orders_of(customer) if o["status"] == "shipped"][0]
    assert shipped["order_number"] in m["content"]
    assert shipped["tracking_number"] in m["content"]
    assert m["meta"]["validation"]["passed"] is True


def test_specific_order_lookup_and_unknown_order(customer):
    o = orders_of(customer)[0]
    d = chat(customer, f"What's the status of {o['order_number']}?")
    assert o["order_number"] in d["message"]["content"]
    d2 = chat(customer, "Where is ORD-000001?")
    assert "couldn't find" in d2["message"]["content"].lower()


def test_conversation_history_and_context(customer):
    d1 = chat(customer, "Hi")
    cid = d1["conversation"]["id"]
    chat(customer, "Where is my order?", cid)
    conv = customer.get(f"/conversations/{cid}").json()
    assert [m["role"] for m in conv["messages"]] == ["user", "assistant", "user", "assistant"]
    listed = customer.get("/conversations", params={"q": "order"}).json()
    assert cid in [c["id"] for c in listed["items"]]


def test_streaming_endpoint_emits_sse_events(customer):
    with customer.client.stream("POST", "/api/v1/chat/stream", headers=customer.h,
                                json={"message": "What is your return policy?"}) as r:
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/event-stream")
        body = "".join(r.iter_text())
    events = parse_sse(body)
    kinds = [e for e, _ in events]
    assert kinds[0] == "meta" and kinds[-1] == "done"
    assert "token" in kinds and "status" in kinds
    done = events[-1][1]
    streamed = "".join(d["text"] for e, d in events if e == "token")
    replaced = [d["text"] for e, d in events if e == "replace"]
    assert (replaced[-1] if replaced else streamed) == done["message"]["content"]
    assert done["conversation"]["id"] == events[0][1]["conversation_id"]


def test_stream_rejects_foreign_conversation(customer, other_customer):
    cid = chat(other_customer, "hello")["conversation"]["id"]
    r = customer.post("/chat/stream", json={"message": "hi", "conversation_id": cid})
    assert r.status_code == 404


def test_regenerate_replaces_last_answer(customer):
    d = chat(customer, "Hello")
    cid = d["conversation"]["id"]
    r = customer.post("/chat/messages", json={"message": "", "conversation_id": cid, "regenerate": True})
    assert r.status_code == 200
    msgs = customer.get(f"/conversations/{cid}").json()["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant"]  # old answer replaced, not appended
    assert customer.get(f"/conversations/{cid}").json()["message_count"] == 2


def test_empty_and_oversized_messages_rejected(customer):
    assert customer.post("/chat/messages", json={"message": "   "}).status_code == 400
    assert customer.post("/chat/messages", json={"message": "x" * 4001}).status_code == 422


def test_card_numbers_are_redacted_before_storage(customer):
    d = chat(customer, "My card 4242 4242 4242 4242 was charged twice")
    msgs = customer.get(f"/conversations/{d['conversation']['id']}").json()["messages"]
    assert "4242 4242 4242 4242" not in msgs[0]["content"]
    assert "REDACTED CARD" in msgs[0]["content"]


def test_feedback_and_delete_conversation(customer):
    d = chat(customer, "Hello")
    r = customer.post("/chat/feedback", json={"message_id": d["message"]["id"], "helpful": True})
    assert r.status_code == 200 and r.json()["saved"]
    # updating feedback is idempotent per message
    assert customer.post("/chat/feedback", json={"message_id": d["message"]["id"], "helpful": False}).status_code == 200
    cid = d["conversation"]["id"]
    assert customer.delete(f"/conversations/{cid}").status_code == 400  # confirmation required
    assert customer.delete(f"/conversations/{cid}", params={"confirm": True}).status_code == 204
    assert customer.get(f"/conversations/{cid}").status_code == 404


def test_attachment_upload_validation(customer):
    ok = customer.post("/chat/attachments", files={"file": ("note.txt", b"order arrived damaged")})
    assert ok.status_code == 201
    fake_png = customer.post("/chat/attachments", files={"file": ("x.png", b"not really a png")})
    assert fake_png.status_code == 400 and fake_png.json()["error"]["code"] == "invalid_file"
    exe = customer.post("/chat/attachments", files={"file": ("run.exe", b"MZ...")})
    assert exe.status_code == 400
    d = customer.post("/chat/messages", json={"message": "See attached", "attachment_ids": [ok.json()["id"]]}).json()
    msgs = customer.get(f"/conversations/{d['conversation']['id']}").json()["messages"]
    assert msgs[0]["attachments"][0]["filename"] == "note.txt"

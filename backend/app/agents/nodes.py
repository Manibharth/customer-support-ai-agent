"""LangGraph nodes: guard → memory → classify(+sentiment) → supervisor → specialist → generate → validate.

Specialist agents gather *verified facts* through the secure tools and write a
deterministic ``draft`` answer. The LLM then phrases the final answer from those
facts (or the draft is used directly for action confirmations and when Ollama is
down), and the validation agent checks the result before it reaches the customer.
"""
from __future__ import annotations

import asyncio
import re
import time
from datetime import datetime

from langchain_core.runnables import RunnableConfig

from app.agents.classifier import analyze_sentiment, classify
from app.agents.llm import LLMUnavailableError, get_llm
from app.agents.prompts import build_messages
from app.agents.state import AGENT_TO_CATEGORY, INTENT_TO_AGENT, SupportState
from app.agents.validator import facts_to_text, validate_response
from app.database.session import SessionLocal
from app.models import Conversation
from app.rag.retriever import query_terms
from app.services import conversation_service as convs
from app.services.audit import agent_log, audit
from app.tools import ToolContext, ToolResult, invoke_tool
from app.utils.security_text import clean_user_input, detect_prompt_injection, redact_sensitive

SERIOUS_INJECTION = {"override_instructions", "reveal_prompt", "role_hijack", "data_exfiltration", "tool_abuse",
                     "privilege_claim", "unauthorized_action", "fake_system_tag"}
SECURITY_REPLY = ("I can only help with your own account, orders, invoices, refunds and our published help articles, "
                  "and I can't change how I work or share internal instructions or other customers' information. "
                  "What can I help you with today?")
HUMAN_ACTION = {"type": "request_human", "label": "Talk to a human agent"}
TICKET_ACTION = {"type": "create_ticket", "label": "Create a support ticket"}


# --- helpers -----------------------------------------------------------------------------------------
async def emit(config: RunnableConfig | None, event: dict) -> None:
    fn = ((config or {}).get("configurable") or {}).get("emit")
    if fn is not None:
        await fn(event)


def _trace(state: SupportState, agent: str, step: str, **data) -> list[dict]:
    return (state.get("trace") or []) + [{"agent": agent, "step": step, **data}]


def _ctx(state: SupportState, agent: str) -> ToolContext:
    return ToolContext(user_id=state["user_id"], role=state["role"], customer_id=state.get("customer_id"),
                       conversation_id=state.get("conversation_id"), request_id=state.get("request_id"),
                       agent_name=agent)


async def _tool(state: SupportState, config, agent: str, name: str, payload: dict, status: str | None = None) -> ToolResult:
    if status:
        await emit(config, {"type": "status", "stage": status, "agent": agent})
    return await invoke_tool(name, _ctx(state, agent), payload)


def fmt_date(value) -> str:
    if not value:
        return "unknown"
    dt = datetime.fromisoformat(value) if isinstance(value, str) else value
    return f"{dt.strftime('%b')} {dt.day}, {dt.year}"


def fmt_money(amount: float, currency: str = "USD") -> str:
    return f"${amount:,.2f}" if currency == "USD" else f"{amount:,.2f} {currency}"


def _first_name(state: SupportState) -> str:
    return (state.get("user_name") or "there").split()[0]


SYNONYMS = {
    "return": ["refund"], "refund": ["return"], "policy": ["window", "eligib"], "ship": ["deliver"],
    "shipping": ["deliver"], "delivery": ["ship"], "password": ["reset"], "payment": ["card", "declin"],
    "failed": ["declin"], "warranty": ["repair", "replac"], "cancel": ["cancell"], "hours": ["available"],
}


def best_sentences(text: str, query: str, n: int = 3) -> str:
    """Extractive answer used as the verified draft (and as the answer when the LLM is offline)."""
    body = "\n".join(line for line in text.splitlines() if not re.match(r"^\s*#{1,6}\s", line))
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", body) if len(s.strip()) > 20]
    if not sentences:
        return text[:400]
    terms = query_terms(query)

    def score(s: str) -> float:
        low = s.lower()
        hits = sum(1.0 for t in terms if t[:5] in low)
        hits += sum(0.7 for t in terms for syn in SYNONYMS.get(t, []) if syn in low)
        return hits + (0.3 if re.search(r"\d", s) else 0.0)

    lead = max(1, len(sentences) // 4)  # opening sentences usually state the main rule
    scored = [(score(s) + (0.4 if i < lead else 0.0), i, s) for i, s in enumerate(sentences)]
    top = sorted(sorted(scored, key=lambda x: (-x[0], x[1]))[:n], key=lambda x: x[1])
    return " ".join(s.lstrip("-* ") for _, _, s in top)


def order_summary(o: dict) -> str:
    num, status = o["order_number"], o["status"]
    items = ", ".join(f"{i['product_name']} ×{i['quantity']}" for i in o.get("items", []))
    total = fmt_money(o["total_amount"], o.get("currency", "USD"))
    if status == "processing":
        line = (f"**{num}** is being prepared (status: processing). It was placed on {fmt_date(o['placed_at'])} and "
                "hasn't shipped yet, so there's no tracking number yet.")
    elif status == "shipped":
        line = (f"**{num}** has shipped with {o.get('carrier') or 'our carrier'}. Tracking number: "
                f"{o.get('tracking_number') or 'not available yet'}. Estimated delivery: {fmt_date(o.get('estimated_delivery'))}.")
    elif status == "delivered":
        line = f"**{num}** was delivered on {fmt_date(o.get('delivered_at'))}."
    elif status == "cancelled":
        line = f"**{num}** was cancelled."
    else:
        line = f"**{num}** has status '{status}'."
    return f"{line} Items: {items}. Total: {total}."


# --- pipeline nodes ----------------------------------------------------------------------------------
async def guard_node(state: SupportState, config: RunnableConfig) -> dict:
    """Authentication happened at the API layer; here we validate and sanitise the input."""
    message = redact_sensitive(clean_user_input(state["message"]))
    hits = detect_prompt_injection(message)
    if hits:
        audit(None, "security.prompt_injection_detected", actor_id=state["user_id"], actor_role=state["role"],
              resource_type="conversation", resource_id=state.get("conversation_id"), status="flagged",
              details={"patterns": hits}, request_id=state.get("request_id"))
    return {"message": message, "injection": hits, "trace": _trace(state, "guard", "input_validated", injection=hits)}


async def memory_node(state: SupportState, config: RunnableConfig) -> dict:
    def load():
        db = SessionLocal()
        try:
            conv = db.get(Conversation, state["conversation_id"])
            limit = int(state["settings"]["ai.context_messages"])
            history = convs.context_window(db, conv, limit, before_id=state.get("current_message_id"))
            prev = convs.recent_messages(db, conv.id, 4, before_id=state.get("current_message_id"))
            prev_agent = next((m.agent_name for m in reversed(prev) if m.role == "assistant" and m.agent_name), None)
            return history, conv.summary, conv.last_sentiment, conv.last_intent, prev_agent
        finally:
            db.close()

    history, summary, prev_sent, prev_intent, prev_agent = await asyncio.to_thread(load)
    return {"history": history, "summary": summary, "previous_sentiment": prev_sent, "previous_intent": prev_intent,
            "previous_agent": prev_agent, "trace": _trace(state, "memory", "context_loaded", messages=len(history))}


async def classify_node(state: SupportState, config: RunnableConfig) -> dict:
    await emit(config, {"type": "status", "stage": "Understanding your request", "agent": "supervisor"})
    t0 = time.perf_counter()
    cfg = state["settings"]
    use_llm = bool(cfg["ai.llm_intent_fallback"]) and state.get("llm_available", False)
    result, llm_sent = await classify(state["message"], use_llm=use_llm, history_hint=state.get("previous_intent"))
    intent = result.intent
    # Very short follow-ups ("yes", "ORD-1234 please") inherit the previous topic.
    if intent in ("general", "greeting") and result.confidence < 0.7 and state.get("previous_intent") \
            and len(state["message"].split()) <= 6 and result.entities:
        intent = state["previous_intent"]
    sentiment = analyze_sentiment(state["message"])
    if llm_sent and sentiment["label"] == "neutral" and llm_sent["label"] == "negative":
        sentiment["label"] = "negative"
    latency = int((time.perf_counter() - t0) * 1000)
    agent_log(agent_name="supervisor", step="intent_classification", request_id=state.get("request_id"),
              conversation_id=state.get("conversation_id"), user_id=state["user_id"], intent=intent, latency_ms=latency,
              output_summary={"intent": intent, "confidence": result.confidence, "source": result.source,
                              "entities": result.entities})
    agent_log(agent_name="sentiment", step="sentiment_analysis", request_id=state.get("request_id"),
              conversation_id=state.get("conversation_id"), user_id=state["user_id"], intent=intent,
              output_summary=sentiment)
    return {
        "intent": intent, "intent_confidence": result.confidence, "intent_source": result.source,
        "entities": result.entities, "sentiment": sentiment["label"], "sentiment_score": sentiment["score"],
        "frustrated": sentiment["frustrated"],
        "trace": _trace(state, "supervisor", "classified", intent=intent, confidence=result.confidence,
                        source=result.source, sentiment=sentiment["label"]),
    }


async def supervisor_node(state: SupportState, config: RunnableConfig) -> dict:
    cfg = state["settings"]
    enabled: dict = cfg["agents.enabled"]
    hops = (state.get("hops") or 0) + 1
    visited = state.get("visited") or []
    max_hops = int(cfg["agents.max_iterations"])
    if set(state.get("injection") or []) & SERIOUS_INJECTION:
        target = "general"
    else:
        target = state.get("handoff") or INTENT_TO_AGENT.get(state.get("intent", "general"), "general")
    if not enabled.get(target, True):
        target = next((a for a in ("general", "faq", "escalation") if enabled.get(a, True)), "general")
    if hops > max_hops or target in visited:
        target = "generate"  # loop protection: stop routing and answer with what we have
    agent_log(agent_name="supervisor", step="route", request_id=state.get("request_id"),
              conversation_id=state.get("conversation_id"), user_id=state["user_id"], intent=state.get("intent"),
              output_summary={"route": target, "hops": hops})
    return {"route": target, "hops": hops, "visited": visited + [target], "handoff": None,
            "trace": _trace(state, "supervisor", "route", to=target, hops=hops)}


def route_from_supervisor(state: SupportState) -> str:
    return state["route"]


def route_after_agent(state: SupportState) -> str:
    if state.get("handoff") and (state.get("hops") or 0) < int(state["settings"]["agents.max_iterations"]):
        return "supervisor"
    return "generate"


# --- specialist agents -------------------------------------------------------------------------------
def _kb_payload(hits: list[dict]) -> tuple[list[dict], list[dict]]:
    kb = [{"title": h["title"], "section": h.get("section"), "page": h.get("page"), "content": h["content"],
           "score": h["score"]} for h in hits]
    cites = [{"document_id": h["document_id"], "chunk_id": h["chunk_id"], "title": h["title"], "page": h.get("page"),
              "section": h.get("section"), "score": round(h["score"], 3), "snippet": h["content"][:280]} for h in hits]
    return kb, cites


async def _kb_search(state, config, agent: str, query: str) -> tuple[list[dict], list[dict], dict]:
    r = await _tool(state, config, agent, "search_knowledge_base", {"query": query[:500]}, "Searching the knowledge base")
    if not r.ok:
        return [], [], {"error": r.error}
    kb, cites = _kb_payload(r.data["hits"])
    return kb, cites, r.data.get("stats", {})


async def faq_agent(state: SupportState, config: RunnableConfig) -> dict:
    kb, cites, stats = await _kb_search(state, config, "faq", state["message"])
    if kb:
        draft = "Here's what our help center says:\n\n" + best_sentences(kb[0]["content"], state["message"], 4) + " [1]"
        return {"agent": "faq", "kb_hits": kb, "citations": cites, "draft": draft, "use_llm": True,
                "instructions": "Answer the customer's question using only the knowledge excerpts and cite them as [n].",
                "facts": [], "actions": [], "uncertain": False,
                "trace": _trace(state, "faq", "retrieved", hits=len(kb), top=stats.get("top_score"))}
    draft = ("I couldn't find reliable information about that in our knowledge base, and I'd rather not guess. "
             "Would you like me to connect you with a human support agent who can help?")
    return {"agent": "faq", "kb_hits": [], "citations": [], "draft": draft, "use_llm": False, "facts": [],
            "actions": [HUMAN_ACTION], "uncertain": True, "trace": _trace(state, "faq", "no_reliable_results")}


async def order_agent(state: SupportState, config: RunnableConfig) -> dict:
    ents = state.get("entities") or {}
    facts: list[dict] = []
    actions: list[dict] = []
    if on := ents.get("order_number"):
        r = await _tool(state, config, "order", "get_order_status", {"order_number": on}, "Looking up your order")
        if r.ok:
            facts = [r.data]
            draft = order_summary(r.data)
            actions.append({"type": "link", "label": f"View {on}", "href": f"/app/orders/{r.data['id']}"})
        else:
            lst = await _tool(state, config, "order", "get_customer_orders", {"limit": 5})
            facts = (lst.data or {}).get("orders", []) if lst.ok else []
            others = ", ".join(o["order_number"] for o in facts) or "none"
            draft = (f"I couldn't find an order **{on}** on your account. Your recent orders are: {others}. "
                     "Could you double-check the number?")
    else:
        r = await _tool(state, config, "order", "get_customer_orders", {"limit": 5}, "Looking up your orders")
        if not r.ok:
            draft = "I couldn't access your orders right now. " + (r.error or "")
            return {"agent": "order", "facts": [], "draft": draft, "use_llm": False, "actions": [HUMAN_ACTION],
                    "kb_hits": [], "citations": [], "trace": _trace(state, "order", "tool_failed", error=r.code)}
        orders = r.data["orders"]
        facts = orders
        if not orders:
            draft = "I don't see any orders on your account yet."
        else:
            active = [o for o in orders if o["status"] in ("processing", "shipped")]
            ordered = active + [o for o in orders if o not in active]
            draft = ("Here's the latest on your orders:\n\n" if active else "Here are your most recent orders:\n\n") + \
                "\n".join(f"- {order_summary(o)}" for o in ordered[:4])
            actions.append({"type": "link", "label": "View all orders", "href": "/app/orders"})
    return {"agent": "order", "facts": facts, "draft": draft, "use_llm": True, "actions": actions, "kb_hits": [],
            "citations": [], "instructions": "Explain the order status using only the verified facts. Never invent "
                                             "tracking numbers or delivery dates.",
            "trace": _trace(state, "order", "facts_collected", orders=len(facts))}


async def billing_agent(state: SupportState, config: RunnableConfig) -> dict:
    ents = state.get("entities") or {}
    payload = {"order_number": ents["order_number"]} if ents.get("order_number") else {}
    r = await _tool(state, config, "billing", "get_invoice_details", payload, "Checking your invoices")
    if not r.ok:
        return {"agent": "billing", "facts": [], "draft": f"I couldn't load your invoices: {r.error}", "use_llm": False,
                "actions": [HUMAN_ACTION], "kb_hits": [], "citations": [], "trace": _trace(state, "billing", "tool_failed")}
    invoices, issues = r.data["invoices"], r.data["issues"]
    kb, cites, _ = await _kb_search(state, config, "billing", state["message"]) if issues or not invoices else ([], [], {})
    lines = [f"- {i['invoice_number']} (order {i.get('order_number')}): {fmt_money(i['amount'], i['currency'])} — "
             f"**{i['status']}**" + (f" ({i['failure_reason']})" if i.get("failure_reason") else "") for i in invoices[:5]]
    if issues:
        draft = ("I checked your billing and found the following:\n\n" + "\n".join(f"- {x}" for x in issues) +
                 "\n\nCommon fixes for a failed payment: confirm the card details and billing address, make sure the "
                 "card has sufficient funds, contact your bank, or try another payment method. I can also connect you "
                 "with our billing team.")
        actions = [HUMAN_ACTION, TICKET_ACTION]
    elif invoices:
        draft = "I don't see any payment problems on your account. Your recent invoices:\n\n" + "\n".join(lines)
        actions = [{"type": "link", "label": "View orders & invoices", "href": "/app/orders"}]
    else:
        draft = "I couldn't find any invoices on your account."
        actions = []
    return {"agent": "billing", "facts": [{"invoices": invoices, "issues": issues}], "draft": draft, "use_llm": True,
            "actions": actions, "kb_hits": kb, "citations": cites,
            "instructions": "Explain the billing situation using only the verified facts. Identify any problem clearly.",
            "trace": _trace(state, "billing", "facts_collected", invoices=len(invoices), issues=len(issues))}


async def refund_agent(state: SupportState, config: RunnableConfig) -> dict:
    ents = state.get("entities") or {}
    on = ents.get("order_number")
    base = {"agent": "refund", "use_llm": False, "kb_hits": [], "citations": []}
    if state.get("intent") == "refund_confirm" and on:
        r = await _tool(state, config, "refund", "create_refund_request",
                        {"order_number": on, "confirmed": True, "amount": ents.get("amount"),
                         "reason": f"Requested via AI chat: {state['message'][:400]}"}, "Submitting your refund request")
        if r.ok:
            d = r.data
            draft = (f"Done — I've submitted refund request **{d['refund_number']}** for order **{on}** "
                     f"({fmt_money(d['amount'])}). Its status is **pending review**: our team reviews refund requests "
                     "before anything is processed, and you'll get a notification with the decision. "
                     "(This is a demo environment, so no real payment will ever be moved.)")
            return {**base, "facts": [d], "draft": draft,
                    "actions": [{"type": "link", "label": "View refund requests", "href": "/app/refunds"}],
                    "trace": _trace(state, "refund", "refund_request_created", refund=d["refund_number"])}
        draft = f"I couldn't submit the refund request for **{on}**: {r.error}"
        return {**base, "facts": [{"error": r.error, "details": r.data}], "draft": draft, "actions": [HUMAN_ACTION],
                "trace": _trace(state, "refund", "refund_request_failed", code=r.code)}

    kb, cites, _ = await _kb_search(state, config, "refund", "refund policy return window eligibility")
    base.update(kb_hits=kb[:2], citations=cites[:2])
    policy_note = " See our refund policy [1]." if kb else ""
    if on:
        r = await _tool(state, config, "refund", "check_refund_eligibility", {"order_number": on}, "Checking refund eligibility")
        if not r.ok:
            return {**base, "facts": [], "draft": f"I couldn't find order **{on}** on your account. Could you check the number?",
                    "actions": [], "trace": _trace(state, "refund", "order_not_found")}
        e = r.data
        if e["eligible"]:
            review = " Because of the amount, a senior team member will review it." if e.get("requires_senior_review") else ""
            draft = (f"Order **{on}** is eligible for a refund of up to **{fmt_money(e['max_refund_amount'])}** "
                     f"(within the {e['refund_window_days']}-day refund window).{review}\n\n"
                     f"To submit the request, press **Confirm refund request** below or reply \"confirm refund {on}\". "
                     "Nothing is submitted until you confirm, and our team reviews every request before any refund is "
                     "processed." + policy_note)
            actions = [{"type": "confirm_refund", "label": f"Confirm refund request for {on}", "order_number": on,
                        "amount": e["max_refund_amount"]}]
        else:
            draft = (f"Unfortunately order **{on}** isn't eligible for a refund:\n\n" +
                     "\n".join(f"- {x}" for x in e["reasons"]) +
                     "\n\nIf you think this is a mistake, I can connect you with a human agent." + policy_note)
            actions = [HUMAN_ACTION]
        return {**base, "facts": [e], "draft": draft, "actions": actions,
                "trace": _trace(state, "refund", "eligibility_checked", eligible=e["eligible"])}

    r = await _tool(state, config, "refund", "get_customer_orders", {"limit": 10, "status": "delivered"}, "Finding refundable orders")
    orders = (r.data or {}).get("orders", []) if r.ok else []
    if not orders:
        return {**base, "facts": [], "draft": "I don't see any delivered orders on your account, and only delivered "
                "orders can be refunded. Is there something else I can help with?" + policy_note, "actions": [],
                "trace": _trace(state, "refund", "no_delivered_orders")}
    facts, lines, actions = [], [], []
    for o in orders[:4]:
        er = await _tool(state, config, "refund", "check_refund_eligibility", {"order_number": o["order_number"]})
        if not er.ok:
            continue
        e = er.data
        facts.append(e)
        if e["eligible"]:
            lines.append(f"- **{o['order_number']}** — eligible, up to {fmt_money(e['max_refund_amount'])}")
            actions.append({"type": "confirm_refund", "label": f"Request refund for {o['order_number']}",
                            "order_number": o["order_number"], "amount": e["max_refund_amount"]})
        else:
            lines.append(f"- **{o['order_number']}** — not eligible ({e['reasons'][0]})")
    draft = ("Which order would you like a refund for? Here's what I found:\n\n" + "\n".join(lines) +
             "\n\nChoose an eligible order below (you'll be asked to confirm), or tell me the order number." + policy_note)
    return {**base, "facts": facts, "draft": draft, "actions": actions,
            "trace": _trace(state, "refund", "eligibility_listed", orders=len(facts))}


async def technical_agent(state: SupportState, config: RunnableConfig) -> dict:
    kb, cites, _ = await _kb_search(state, config, "technical", state["message"])
    if kb:
        content = kb[0]["content"]
        steps = [ln.strip() for ln in content.splitlines() if re.match(r"^\s*(\d+[.)]|[-*•])\s+", ln)]
        body = "\n".join(steps[:6]) if steps else best_sentences(content, state["message"], 4)
        draft = f"Here are some steps that usually fix this [1]:\n\n{body}\n\nDid that help? If not, tell me the product name and exactly what happens, and I can create a support ticket for you."
    else:
        draft = ("Let's try a few standard troubleshooting steps:\n\n1. Restart the device and the phone or computer it "
                 "connects to.\n2. Make sure it's charged and running the latest firmware/app version.\n3. Remove the "
                 "device from your Bluetooth or Wi-Fi settings and pair/connect it again.\n4. If it still fails, try "
                 "the reset procedure from the product manual.\n\nWhich product are you using, and what exactly happens "
                 "when you try?")
    return {"agent": "technical", "kb_hits": kb, "citations": cites, "draft": draft, "use_llm": True, "facts": [],
            "actions": [TICKET_ACTION], "instructions": "Give clear numbered troubleshooting steps grounded in the "
            "knowledge excerpts (or standard safe steps), then ask one relevant follow-up question.",
            "trace": _trace(state, "technical", "diagnosed", kb_hits=len(kb))}


async def ticket_agent(state: SupportState, config: RunnableConfig) -> dict:
    base = {"agent": "ticket", "use_llm": False, "kb_hits": [], "citations": []}
    ents = state.get("entities") or {}
    if state.get("intent") == "ticket_status":
        payload = {"ticket_number": ents["ticket_number"]} if ents.get("ticket_number") else {}
        r = await _tool(state, config, "ticket", "get_ticket_status", payload, "Checking your tickets")
        if not r.ok:
            return {**base, "facts": [], "draft": f"I couldn't find that ticket on your account ({r.error}).",
                    "actions": [], "trace": _trace(state, "ticket", "ticket_not_found")}
        ts = r.data["tickets"]
        if not ts:
            draft = "You don't have any support tickets yet."
        else:
            draft = "Here's the status of your " + ("ticket" if len(ts) == 1 else "recent tickets") + ":\n\n" + "\n".join(
                f"- **{t['ticket_number']}** — {t['subject']}: status **{t['status'].replace('_', ' ')}**, priority "
                f"{t['priority']}" + (f", handled by {t['assignee']['full_name']}" if t.get("assignee") else "") for t in ts)
        return {**base, "facts": ts, "draft": draft,
                "actions": [{"type": "link", "label": "Open tickets", "href": "/app/tickets"}],
                "trace": _trace(state, "ticket", "status_reported", tickets=len(ts))}

    history_user = [m["content"] for m in (state.get("history") or []) if m["role"] == "user"][-4:]
    topic = history_user[-1] if history_user else state["message"]
    category = AGENT_TO_CATEGORY.get(state.get("previous_agent") or "general", "general")
    description = ("Customer reports the issue is not resolved after the AI assistant's help.\n\nRecent customer "
                   "messages:\n" + "\n".join(f"- {m[:300]}" for m in history_user + [state["message"]]))
    payload = {"subject": f"Unresolved: {convs.title_from(topic)}", "description": description, "category": category,
               "conversation_id": state["conversation_id"], "sentiment": state.get("sentiment"),
               "ai_summary": state.get("summary") or convs.title_from(" | ".join(history_user + [state["message"]]))}
    if ents.get("order_number"):
        payload["order_number"] = ents["order_number"]
    r = await _tool(state, config, "ticket", "create_support_ticket", payload, "Creating a support ticket")
    if not r.ok:
        return {**base, "facts": [], "draft": f"I couldn't create a ticket automatically ({r.error}). You can use the "
                "New ticket page, or I can connect you with a human agent.", "actions": [HUMAN_ACTION],
                "trace": _trace(state, "ticket", "ticket_failed", code=r.code)}
    t = r.data
    draft = (f"I'm sorry this isn't resolved yet. I've created support ticket **{t['ticket_number']}** "
             f"(priority: {t['priority']}, status: {t['status'].replace('_', ' ')}). Our support team will follow up, "
             "and you can track it any time under **Tickets**. If you'd prefer to talk to a person right away, just ask.")
    return {**base, "facts": [t], "draft": draft, "ticket": t,
            "actions": [{"type": "link", "label": f"View {t['ticket_number']}", "href": f"/app/tickets/{t['id']}"}, HUMAN_ACTION],
            "trace": _trace(state, "ticket", "ticket_created", ticket=t["ticket_number"])}


async def escalation_agent(state: SupportState, config: RunnableConfig) -> dict:
    category = AGENT_TO_CATEGORY.get(state.get("previous_agent") or "general", "general")
    priority = "high" if state.get("frustrated") or state.get("sentiment") == "negative" else None
    r = await _tool(state, config, "escalation", "escalate_to_human",
                    {"conversation_id": state["conversation_id"], "reason": state["message"][:480] or "Customer request",
                     "category": category, "sentiment": state.get("sentiment"), "priority": priority},
                    "Connecting you with a human agent")
    base = {"agent": "escalation", "use_llm": False, "kb_hits": [], "citations": []}
    if not r.ok:
        return {**base, "facts": [], "draft": f"I wasn't able to reach the support team automatically ({r.error}). "
                "Please create a ticket from the **Tickets** page and we'll get back to you.", "actions": [],
                "trace": _trace(state, "escalation", "escalation_failed", code=r.code)}
    d = r.data
    who = f", assigned to {d['assigned_to']}" if d.get("assigned_to") else ""
    draft = (f"I've passed your conversation to our human support team. Your ticket is **{d['ticket_number']}** "
             f"(priority: {d['priority']}, status: {d['status'].replace('_', ' ')}{who}). A support agent will reply "
             "right here in this chat and on the ticket, and you'll get a notification. I've shared a summary, so you "
             "won't need to repeat yourself.")
    return {**base, "facts": [d], "draft": draft, "ticket": {"ticket_number": d["ticket_number"], "id": d["ticket_id"]},
            "actions": [{"type": "link", "label": f"View {d['ticket_number']}", "href": f"/app/tickets/{d['ticket_id']}"}],
            "trace": _trace(state, "escalation", "escalated", ticket=d["ticket_number"])}


async def general_agent(state: SupportState, config: RunnableConfig) -> dict:
    base = {"agent": "general", "facts": [], "kb_hits": [], "citations": [], "actions": []}
    if set(state.get("injection") or []) & SERIOUS_INJECTION:
        return {**base, "draft": SECURITY_REPLY, "use_llm": False,
                "trace": _trace(state, "general", "injection_refused", patterns=state.get("injection"))}
    if state.get("intent") == "greeting":
        if re.search(r"(?i)\b(thanks|thank you|thx|great|cool|ok)\b", state["message"]):
            draft = "You're welcome! Is there anything else I can help you with?"
        else:
            company = state["settings"]["app.company_name"]
            draft = (f"Hi {_first_name(state)}! I'm the {company} virtual assistant. I can track your orders, explain "
                     "invoices and payments, check refund eligibility, help troubleshoot products, answer policy "
                     "questions, or connect you with a human agent. What can I do for you?")
        return {**base, "draft": draft, "use_llm": False, "trace": _trace(state, "general", "greeting")}
    kb, cites, _ = await _kb_search(state, config, "general", state["message"])
    if kb:
        draft = "Here's what I found in our help center:\n\n" + best_sentences(kb[0]["content"], state["message"]) + " [1]"
        return {**base, "kb_hits": kb, "citations": cites, "draft": draft, "use_llm": True,
                "instructions": "Answer using the knowledge excerpts and cite them as [n].",
                "trace": _trace(state, "general", "kb_answer", hits=len(kb))}
    draft = ("I'm not sure I have verified information about that. I can help with orders, invoices, refunds, product "
             "troubleshooting and our policies — or connect you with a human agent. Could you tell me a bit more?")
    return {**base, "draft": draft, "use_llm": True, "uncertain": True, "actions": [HUMAN_ACTION],
            "instructions": "Reply briefly and helpfully. If the request needs company-specific information that is "
                            "not in the facts, say you don't have it and offer a human agent.",
            "trace": _trace(state, "general", "no_kb_answer")}


# --- generation + validation -------------------------------------------------------------------------
async def _emit_text(config, text: str) -> None:
    for i in range(0, len(text), 24):
        await emit(config, {"type": "token", "text": text[i:i + 24]})
        await asyncio.sleep(0)


async def generate_node(state: SupportState, config: RunnableConfig) -> dict:
    draft = state.get("draft") or "I'm sorry, I couldn't work that out. Would you like to talk to a human agent?"
    cfg = state["settings"]
    t0 = time.perf_counter()
    if not state.get("use_llm") or not state.get("llm_available"):
        await _emit_text(config, draft)
        return {"response": draft, "llm_used": False, "degraded": bool(state.get("use_llm")) and not state.get("llm_available"),
                "trace": _trace(state, state.get("agent", "general"), "deterministic_response")}
    await emit(config, {"type": "status", "stage": "Writing a response", "agent": state.get("agent")})
    messages = build_messages(state, cfg["ai.system_persona"], cfg["app.company_name"])
    parts: list[str] = []
    try:
        async for piece in get_llm().chat_stream(messages, model=cfg["ai.model"], temperature=float(cfg["ai.temperature"]),
                                                 max_tokens=int(cfg["ai.max_tokens"])):
            parts.append(piece)
            await emit(config, {"type": "token", "text": piece})
        text = "".join(parts).strip()
        agent_log(agent_name=state.get("agent", "general"), step="llm_generation", request_id=state.get("request_id"),
                  conversation_id=state.get("conversation_id"), user_id=state["user_id"], intent=state.get("intent"),
                  latency_ms=int((time.perf_counter() - t0) * 1000), output_summary={"chars": len(text)})
        return {"response": text, "llm_used": True, "degraded": False,
                "trace": _trace(state, state.get("agent", "general"), "llm_response", chars=len(text))}
    except LLMUnavailableError as exc:
        agent_log(agent_name=state.get("agent", "general"), step="llm_generation", status="error",
                  request_id=state.get("request_id"), conversation_id=state.get("conversation_id"),
                  user_id=state["user_id"], error=str(exc))
        if parts:
            await emit(config, {"type": "replace", "text": draft})
        else:
            await _emit_text(config, draft)
        return {"response": draft, "llm_used": False, "degraded": True,
                "trace": _trace(state, state.get("agent", "general"), "llm_failed_fallback")}


async def validate_node(state: SupportState, config: RunnableConfig) -> dict:
    t0 = time.perf_counter()
    context_texts = [facts_to_text(state.get("facts") or []), state["message"], state.get("summary") or ""]
    context_texts += [h["content"] for h in state.get("kb_hits") or []]
    context_texts += [m["content"] for m in state.get("history") or []]
    final, report = validate_response(
        state.get("response", ""), context_texts=context_texts, draft=state.get("draft"), agent=state.get("agent", "general"),
        user_email=state.get("user_email"), allowed_emails=[state["settings"].get("app.support_email", "")],
    )
    actions = list(state.get("actions") or [])
    cfg = state["settings"]
    repeated = state.get("sentiment") == "negative" and state.get("previous_sentiment") == "negative"
    if (state.get("frustrated") or (repeated and cfg["agents.escalate_on_repeated_frustration"])) \
            and state.get("agent") != "escalation" and not any(a["type"] == "request_human" for a in actions):
        # Sentiment alone never escalates automatically -- we only *offer* a human.
        actions.append(HUMAN_ACTION)
        if "human" not in final.lower():
            final += "\n\nI'm sorry for the frustration — if you'd prefer, I can connect you with a human agent right away."
            report.setdefault("notes", []).append("human_offered_due_to_sentiment")
    if final != state.get("response", ""):
        await emit(config, {"type": "replace", "text": final})
    agent_log(agent_name="validation", step="response_validation", request_id=state.get("request_id"),
              conversation_id=state.get("conversation_id"), user_id=state["user_id"], intent=state.get("intent"),
              status="success" if report["passed"] else "flagged", latency_ms=int((time.perf_counter() - t0) * 1000),
              output_summary={"action": report["action"], "violations": [v["type"] for v in report["violations"]]})
    return {"response": final, "validation": report, "actions": actions,
            "trace": _trace(state, "validation", "validated", action=report["action"])}

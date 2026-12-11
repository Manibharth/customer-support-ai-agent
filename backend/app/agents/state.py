from __future__ import annotations

from typing import Any, TypedDict

INTENTS = [
    "greeting", "faq", "order_status", "billing", "refund", "refund_confirm", "technical",
    "ticket_create", "ticket_status", "human", "general",
]

INTENT_TO_AGENT = {
    "greeting": "general", "general": "general", "faq": "faq", "order_status": "order", "billing": "billing",
    "refund": "refund", "refund_confirm": "refund", "technical": "technical", "ticket_create": "ticket",
    "ticket_status": "ticket", "human": "escalation",
}

AGENT_TO_CATEGORY = {"order": "order", "billing": "billing", "refund": "refund", "technical": "technical",
                     "faq": "general", "general": "general", "ticket": "general", "escalation": "general"}


class SupportState(TypedDict, total=False):
    # identity (from the verified JWT -- never from the model)
    user_id: int
    role: str
    customer_id: int | None
    user_name: str
    user_email: str
    conversation_id: int
    request_id: str

    # input + memory
    message: str
    history: list[dict]
    summary: str | None
    previous_sentiment: str | None
    previous_intent: str | None
    previous_agent: str | None
    current_message_id: int | None
    llm_available: bool
    injection: list[str]

    # classification
    intent: str
    intent_confidence: float
    intent_source: str
    entities: dict[str, Any]
    sentiment: str
    sentiment_score: float
    frustrated: bool

    # routing
    route: str
    hops: int
    visited: list[str]
    handoff: str | None

    # agent outputs
    agent: str
    facts: list[dict]
    kb_hits: list[dict]
    citations: list[dict]
    draft: str
    instructions: str
    use_llm: bool
    actions: list[dict]
    ticket: dict | None
    uncertain: bool

    # generation + validation
    response: str
    llm_used: bool
    degraded: bool
    validation: dict
    trace: list[dict]
    settings: dict

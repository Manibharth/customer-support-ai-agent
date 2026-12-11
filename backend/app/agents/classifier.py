"""Intent classification and sentiment analysis.

Small local models are unreliable at free-form routing, so classification is
*rules first*: deterministic regex scoring handles the common cases instantly.
Only when the rules are unsure do we ask the LLM, and even then the answer must
pass a strict JSON schema + Pydantic validation, otherwise we fall back.
"""
from __future__ import annotations

import asyncio
import json
import re
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from app.agents.llm import LLMUnavailableError, get_llm
from app.agents.state import INTENTS

ORDER_RE = re.compile(r"\bORD-\d{4,8}\b", re.I)
TICKET_RE = re.compile(r"\bTCK-\d{4,8}\b", re.I)
AMOUNT_RE = re.compile(r"(?:\$|USD\s?)(\d{1,6}(?:\.\d{1,2})?)", re.I)

RULES: list[tuple[str, float, re.Pattern]] = [
    ("refund_confirm", 0.99, re.compile(r"(?i)\b(confirm|yes,? (please )?submit|go ahead)\b.{0,40}\brefund\b|\brefund\b.{0,30}\bconfirm(ed)?\b")),
    ("human", 0.95, re.compile(r"(?i)\b(human|real person|live (agent|person|chat)|speak (to|with) (an? |the )?(agent|someone|somebody|representative|person|manager|supervisor)|talk (to|with) (an? |the )?(agent|human|someone|somebody|person|representative|manager)|customer service rep|representative|escalate|connect me)\b")),
    ("ticket_status", 0.92, re.compile(r"(?i)\bTCK-\d+\b|\b(status|update|progress)\b.{0,25}\b(my |the )?(support )?tickets?\b|\bmy tickets?\b")),
    ("ticket_create", 0.88, re.compile(r"(?i)\b(not (been )?(resolved|fixed|solved)|issue (is )?(still )?(not|un)resolved|still (not|doesn'?t|isn'?t|won'?t|broken|having|the same)|didn'?t (help|work|fix)|(open|create|raise|file|submit|log) (a |an )?(support )?(ticket|complaint|case)|unresolved|nothing (works|worked|helped))\b")),
    ("faq", 0.9, re.compile(r"(?i)\b(return|refund|shipping|warranty|privacy|cancell?ation|exchange) polic(y|ies)\b|\bpolicy\b.{0,20}\b(return|refund|shipping)|\b(reset|forgot|forgotten|change) (my )?password\b|\bpassword reset\b")),
    ("refund", 0.9, re.compile(r"(?i)\b(refund|money back|reimburse(ment)?|return (my|the|this|an|it)|send (it|this) back|want to return|return an? (order|item))\b")),
    ("billing", 0.86, re.compile(r"(?i)\b(payment|paid|pay|charged?|charges|billing|billed|bill|invoices?|card (was |got )?(declined|rejected)|declined|double[- ]charged|overcharged|receipt|transaction)\b")),
    ("order_status", 0.86, re.compile(r"(?i)\bORD-\d+\b|\bwhere('?s| is) my (order|package|parcel|delivery|stuff|item)|\b(track|tracking)\b|\border status\b|\b(shipped|shipping status|out for delivery)\b|\bwhen will (it|my order|my package|it) (arrive|come|be delivered)|\bmy (recent |last )?orders?\b|\bdelivery (date|status)\b")),
    ("technical", 0.78, re.compile(r"(?i)\b(not working|doesn'?t work|won'?t (turn on|connect|pair|charge|start|sync)|error|bug|crash(es|ing)?|broken|bluetooth|wi-?fi|firmware|pair(ing)?|connect(ion|ing)?|set ?up|install|troubleshoot|reboot|restart|frozen|no sound|battery|overheat|update failed|app (keeps|won'?t))\b")),
    ("faq", 0.74, re.compile(r"(?i)\b(how (do|can|long|much)|what (is|are)|do you|can i|is there|policy|policies|warranty|shipping|delivery time|hours|contact|account|log ?in|sign ?in|password|cancel|exchange|international|gift)\b")),
    ("greeting", 0.9, re.compile(r"(?i)^\s*(hi|hello|hey|hiya|good (morning|afternoon|evening)|thanks|thank you|thx|ok(ay)?|cool|great)[\s!.,]*(there|team)?[\s!.]*$")),
]

NEGATIVE = {
    "angry": 2, "furious": 3, "frustrated": 2, "frustrating": 2, "terrible": 2, "awful": 2, "horrible": 2, "worst": 3,
    "useless": 2, "ridiculous": 2, "unacceptable": 3, "disappointed": 2, "disappointing": 2, "annoyed": 2,
    "annoying": 1, "hate": 2, "scam": 3, "waste": 2, "fed up": 3, "sick of": 3, "never again": 3, "upset": 2,
    "bad": 1, "poor": 1, "broken": 1, "late": 1, "still": 1, "again": 1, "nobody": 1, "ignored": 2, "rude": 2,
    "wrong": 1, "missing": 1, "damaged": 1, "not happy": 2, "unhappy": 2, "complaint": 1, "lawyer": 3,
}
POSITIVE = {"thanks": 1, "thank you": 2, "great": 1, "awesome": 2, "perfect": 2, "love": 2, "excellent": 2,
            "helpful": 2, "appreciate": 2, "wonderful": 2, "amazing": 2, "happy": 1, "good": 1, "resolved": 1}
NEGATORS = re.compile(r"(?i)\b(not|never|no|n't)\s+(\w+\s+)?$")


class IntentResult(BaseModel):
    intent: str
    confidence: float = Field(ge=0, le=1)
    source: Literal["rules", "llm", "fallback"] = "rules"
    entities: dict = Field(default_factory=dict)


class LLMClassification(BaseModel):
    intent: Literal[tuple(INTENTS)]  # type: ignore[valid-type]
    confidence: float = Field(ge=0, le=1)
    sentiment: Literal["positive", "neutral", "negative"] = "neutral"
    order_number: str | None = None


LLM_SCHEMA = {
    "type": "object",
    "properties": {
        "intent": {"type": "string", "enum": INTENTS},
        "confidence": {"type": "number"},
        "sentiment": {"type": "string", "enum": ["positive", "neutral", "negative"]},
        "order_number": {"type": ["string", "null"]},
    },
    "required": ["intent", "confidence", "sentiment"],
}


def extract_entities(text: str) -> dict:
    ents: dict = {}
    if m := ORDER_RE.search(text):
        ents["order_number"] = m.group(0).upper()
    if m := TICKET_RE.search(text):
        ents["ticket_number"] = m.group(0).upper()
    if m := AMOUNT_RE.search(text):
        ents["amount"] = float(m.group(1))
    return ents


def classify_rules(text: str) -> IntentResult:
    entities = extract_entities(text)
    scores: dict[str, float] = {}
    for intent, weight, pattern in RULES:
        if pattern.search(text):
            scores[intent] = max(scores.get(intent, 0.0), weight)
    if "refund_confirm" in scores and "order_number" not in entities:
        scores.pop("refund_confirm")  # confirmation must name the order explicitly
    if "refund_confirm" in scores:
        return IntentResult(intent="refund_confirm", confidence=0.99, entities=entities)
    # A policy question about returns/refunds is an FAQ, not a refund request.
    if scores.get("faq", 0) >= 0.9 and "refund" in scores and not re.search(r"(?i)\b(i want|i'd like|i would like|can i get|give me|process|request)\b", text):
        scores.pop("refund")
    # Password reset is an account FAQ, not a device "reset" technical issue.
    if re.search(r"(?i)password", text):
        scores.pop("technical", None)
    if "order_number" in entities and not ({"refund", "billing", "ticket_create", "human"} & set(scores)):
        scores["order_status"] = max(scores.get("order_status", 0), 0.9)
    if not scores:
        return IntentResult(intent="general", confidence=0.3, entities=entities)
    intent = max(scores.items(), key=lambda kv: kv[1])[0]
    confidence = scores[intent]
    if len(scores) > 1:
        ordered = sorted(scores.values(), reverse=True)
        if ordered[0] - ordered[1] < 0.03:
            confidence -= 0.1  # ambiguous
    return IntentResult(intent=intent, confidence=round(confidence, 2), entities=entities)


def analyze_sentiment(text: str) -> dict:
    low = text.lower()
    neg = pos = 0.0
    for word, w in NEGATIVE.items():
        for m in re.finditer(rf"\b{re.escape(word)}\b", low):
            neg += w
    for word, w in POSITIVE.items():
        for m in re.finditer(rf"\b{re.escape(word)}\b", low):
            if NEGATORS.search(low[: m.start()]):
                neg += w
            else:
                pos += w
    letters = [c for c in text if c.isalpha()]
    caps_ratio = sum(c.isupper() for c in letters) / len(letters) if len(letters) > 12 else 0.0
    if caps_ratio > 0.6:
        neg += 2
    if text.count("!") >= 3:
        neg += 1
    score = pos - neg
    label = "negative" if score <= -2 else "positive" if score >= 1.5 else "neutral"
    return {"label": label, "score": round(score, 2), "frustrated": score <= -4 or (label == "negative" and caps_ratio > 0.6)}


async def classify(text: str, *, use_llm: bool, history_hint: str | None = None, timeout: float = 25.0) -> tuple[IntentResult, dict | None]:
    """Returns (intent, llm_sentiment_or_None)."""
    result = classify_rules(text)
    if result.confidence >= 0.7 or not use_llm:
        return result, None
    prompt = (
        "Classify the customer's latest support message.\n"
        f"Allowed intents: {', '.join(INTENTS)}.\n"
        "faq = general questions answerable from help articles/policies; order_status = where is my order/tracking; "
        "billing = payments/invoices/charges; refund = wants money back for an order; technical = device/app problem; "
        "ticket_create = issue still unresolved; ticket_status = asks about an existing ticket; human = wants a person; "
        "greeting = hello/thanks only; general = anything else.\n"
        + (f"Previous topic: {history_hint}\n" if history_hint else "")
        + "Respond with JSON only."
    )
    try:
        raw = await asyncio.wait_for(get_llm().chat(
            [{"role": "system", "content": prompt}, {"role": "user", "content": text[:1500]}],
            temperature=0.0, max_tokens=80, json_schema=LLM_SCHEMA), timeout=timeout)
        parsed = LLMClassification.model_validate(json.loads(raw))
        entities = result.entities
        if parsed.order_number and ORDER_RE.fullmatch(parsed.order_number.strip()) and "order_number" not in entities:
            # Only accept an order number the customer actually typed.
            if parsed.order_number.strip().upper() in text.upper():
                entities["order_number"] = parsed.order_number.strip().upper()
        if parsed.intent == "refund_confirm" and "order_number" not in entities:
            parsed.intent = "refund"
        if parsed.confidence < 0.4:
            return IntentResult(intent=result.intent, confidence=result.confidence, source="fallback", entities=entities), None
        return (IntentResult(intent=parsed.intent, confidence=round(min(parsed.confidence, 0.85), 2), source="llm",
                             entities=entities), {"label": parsed.sentiment})
    except (LLMUnavailableError, TimeoutError, ValueError, ValidationError, json.JSONDecodeError):
        return IntentResult(intent=result.intent, confidence=result.confidence, source="fallback",
                            entities=result.entities), None

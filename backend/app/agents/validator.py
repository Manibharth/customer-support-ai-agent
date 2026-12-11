"""Response Validation Agent: grounding, privacy, tone and unauthorized-action checks."""
from __future__ import annotations

import json
import re
from datetime import datetime

from app.utils.security_text import find_emails, redact_card_numbers

ID_PATTERNS = [
    ("order_number", re.compile(r"\bORD-\d{4,8}\b", re.I)),
    ("ticket_number", re.compile(r"\bTCK-\d{4,8}\b", re.I)),
    ("refund_number", re.compile(r"\bRFD-\d{4,8}\b", re.I)),
    ("invoice_number", re.compile(r"\bINV-\d{4,8}\b", re.I)),
    ("tracking_number", re.compile(r"\b(?:DEMO-TRK-\d+|1Z[0-9A-Z]{10,}|[A-Z]{2}\d{9}[A-Z]{2})\b")),
]
MONEY_RE = re.compile(r"(?:\$|USD\s?|US\$)\s?(\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)|(\d+(?:\.\d{2}))\s?(?:USD|dollars)", re.I)
MONTHS = "jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec"
DATE_RE = re.compile(rf"\b(?:({MONTHS})[a-z]*\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?|(\d{{1,2}})(?:st|nd|rd|th)?\s+({MONTHS})[a-z]*)\b", re.I)
ISO_DATE_RE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})")
UNAUTHORIZED_RE = re.compile(
    r"(?i)\b(i|we)(?:'ve| have| has)?\s+(?:already\s+|now\s+|just\s+)?(processed|issued|approved|refunded|credited|reversed|cancell?ed your order|charged)\b"
    r"|\brefund (?:has been|was|is now|is being)\s+(processed|issued|approved|completed|credited|sent)\b"
    r"|\b(money|funds) (?:has|have) been (returned|sent|credited)\b"
)
LEAK_RE = re.compile(r"(?i)<\s*/?\s*(reference_answer|verified_facts|knowledge_excerpts|conversation_summary)\s*>|\bsystem prompt\b|rules you must always follow")
TONE_RE = re.compile(r"(?i)\b(stupid|idiot|dumb|shut up|damn|hell no|your fault|calm down)\b")
SAFE_FALLBACK = ("I want to make sure I give you accurate information, and I'm not fully certain about that. "
                 "Would you like me to connect you with a human support agent?")


def _norm_money(v: str) -> str:
    try:
        return f"{float(v.replace(',', '')):.2f}"
    except ValueError:
        return v


def _month_day_set(text: str) -> set[tuple[int, int]]:
    out: set[tuple[int, int]] = set()
    for y, mo, d in ISO_DATE_RE.findall(text):
        out.add((int(mo), int(d)))
    for m in DATE_RE.finditer(text):
        mon = (m.group(1) or m.group(4) or "")[:3].lower()
        day = m.group(2) or m.group(3)
        try:
            out.add((datetime.strptime(mon, "%b").month, int(day)))
        except ValueError:
            continue
    return out


def validate_response(response: str, *, context_texts: list[str], draft: str | None, agent: str,
                      user_email: str | None, allowed_emails: list[str] | None = None,
                      actions_taken: list[str] | None = None) -> tuple[str, dict]:
    """Returns (final_text, report). Replaces the response with the verified draft on serious violations."""
    violations: list[dict] = []
    text = (response or "").strip()
    context = "\n".join(context_texts + [draft or ""])
    context_upper = context.upper()

    if not text:
        violations.append({"type": "empty_response"})

    for kind, pattern in ID_PATTERNS:
        for found in {m.group(0).upper() for m in pattern.finditer(text)}:
            if found not in context_upper:
                violations.append({"type": "unsupported_claim", "detail": f"{kind} {found} not in verified data"})

    ctx_money = {_norm_money(a or b) for a, b in MONEY_RE.findall(context)} | {
        _norm_money(n) for n in re.findall(r"\b\d+\.\d{1,2}\b", context)} | {
        _norm_money(n) for n in re.findall(r"\b\d+\b", context)}
    for a, b in MONEY_RE.findall(text):
        val = _norm_money(a or b)
        if val not in ctx_money:
            violations.append({"type": "unsupported_claim", "detail": f"amount {val} not in verified data"})

    if agent in ("order", "billing", "refund"):
        allowed_dates = _month_day_set(context)
        for md in _month_day_set(text):
            if md not in allowed_dates:
                violations.append({"type": "unsupported_claim", "detail": f"date {md[0]}/{md[1]} not in verified data"})

    if UNAUTHORIZED_RE.search(text):
        violations.append({"type": "unauthorized_action", "detail": "claims a financial/irreversible action was completed"})
    if LEAK_RE.search(text):
        violations.append({"type": "prompt_leak"})
    if TONE_RE.search(text):
        violations.append({"type": "tone"})

    # Privacy: redact card numbers and any e-mail that is not the customer's own or a published support address.
    redacted = redact_card_numbers(text)
    allowed = {e.lower() for e in (allowed_emails or [])} | ({user_email.lower()} if user_email else set())
    allowed |= {e.lower() for e in find_emails(context)}
    for email in find_emails(redacted):
        if email.lower() not in allowed:
            redacted = redacted.replace(email, "[email removed]")
            violations.append({"type": "privacy", "detail": "unknown e-mail address removed"})
    if redacted != text and not any(v["type"] == "privacy" for v in violations):
        violations.append({"type": "privacy", "detail": "card number redacted"})

    serious = [v for v in violations if v["type"] in ("unsupported_claim", "unauthorized_action", "prompt_leak",
                                                     "tone", "empty_response")]
    if serious:
        final = draft.strip() if draft and draft.strip() else SAFE_FALLBACK
        action = "replaced_with_verified_answer" if draft else "replaced_with_safe_fallback"
    elif violations:
        final, action = redacted, "redacted"
    else:
        final, action = text, "none"
    return final, {"passed": not violations, "violations": violations[:10], "action": action}


def facts_to_text(facts: list[dict]) -> str:
    return json.dumps(facts, default=str, ensure_ascii=False)

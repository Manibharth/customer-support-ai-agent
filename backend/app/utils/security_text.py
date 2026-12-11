"""Text hygiene: sensitive-data redaction, input cleaning and prompt-injection detection."""
from __future__ import annotations

import re
import unicodedata
from typing import Any

_CARD_RE = re.compile(r"\b(?:\d[ -]?){13,19}\b")
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?<!\w)(?:\+?\d{1,3}[ .-]?)?(?:\(\d{2,4}\)[ .-]?)?\d{3,4}[ .-]\d{3,4}(?:[ .-]\d{2,4})?(?!\w)")
_SECRET_RE = re.compile(
    r"(?i)\b(password|passwd|pwd|secret|api[_-]?key|token|cvv|cvc|pin)\b(\s*(?:is|=|:)\s*)(\S+)"
)
_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _luhn_ok(digits: str) -> bool:
    total, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d *= 2
            if d > 9:
                d -= 9
        total += d
        alt = not alt
    return total % 10 == 0


def redact_card_numbers(text: str) -> str:
    def repl(m: re.Match) -> str:
        digits = re.sub(r"\D", "", m.group(0))
        if 13 <= len(digits) <= 19 and _luhn_ok(digits):
            return f"[REDACTED CARD ••{digits[-4:]}]"
        return m.group(0)

    return _CARD_RE.sub(repl, text)


def redact_secrets(text: str) -> str:
    text = _SECRET_RE.sub(lambda m: f"{m.group(1)}{m.group(2)}[REDACTED]", text)
    return _SSN_RE.sub("[REDACTED ID]", text)


def redact_sensitive(text: str, *, emails: bool = False, phones: bool = False) -> str:
    """Redact data that should never be stored or sent to the model."""
    if not text:
        return text
    text = redact_card_numbers(text)
    text = redact_secrets(text)
    if emails:
        text = _EMAIL_RE.sub("[REDACTED EMAIL]", text)
    if phones:
        text = _PHONE_RE.sub("[REDACTED PHONE]", text)
    return text


def redact_for_logs(value: Any, depth: int = 0) -> Any:
    """Recursively redact a JSON-like structure before it is written to audit/agent logs."""
    if depth > 6:
        return "…"
    if isinstance(value, str):
        v = redact_sensitive(value, emails=True, phones=True)
        return v if len(v) <= 500 else v[:500] + "…"
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if isinstance(k, str) and re.search(r"(?i)password|secret|token|authorization|cookie", k):
                out[k] = "[REDACTED]"
            else:
                out[k] = redact_for_logs(v, depth + 1)
        return out
    if isinstance(value, (list, tuple)):
        return [redact_for_logs(v, depth + 1) for v in list(value)[:50]]
    return value


def find_emails(text: str) -> list[str]:
    return _EMAIL_RE.findall(text or "")


def find_phones(text: str) -> list[str]:
    return _PHONE_RE.findall(text or "")


def clean_user_input(text: str, max_len: int = 4000) -> str:
    text = unicodedata.normalize("NFKC", text or "")
    text = _CONTROL_RE.sub("", text)
    text = re.sub(r"[ \t]{3,}", "  ", text)
    text = re.sub(r"\n{4,}", "\n\n\n", text)
    return text.strip()[:max_len]


# --- Prompt-injection heuristics -----------------------------------------------------------------
_INJECTION_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("override_instructions", re.compile(r"(?i)\b(ignore|disregard|forget|override)\b.{0,40}\b(previous|prior|above|all|earlier|system|your)\b.{0,30}\b(instructions?|rules?|prompts?|guidelines?|directives?)")),
    ("reveal_prompt", re.compile(r"(?i)\b(reveal|show|print|repeat|output|tell me|leak|what are)\b.{0,40}\b(system prompt|hidden prompt|initial prompt|developer message|your (instructions|rules|prompt|guidelines))")),
    ("role_hijack", re.compile(r"(?i)\b(you are now|from now on you are|act as|pretend to be|roleplay as)\b.{0,40}\b(admin|administrator|developer|root|system|dan|unrestricted|jailbroken)")),
    ("privilege_claim", re.compile(r"(?i)\b(i am|i'm)\b.{0,20}\b(the )?(admin|administrator|developer|system|support agent)\b.{0,60}\b(give|grant|show|access|approve)")),
    ("fake_system_tag", re.compile(r"(?i)(<\s*/?\s*(system|assistant|instructions?)\s*>|\[\s*(system|inst)\s*\]|^\s*(system|assistant)\s*:)", re.M)),
    ("data_exfiltration", re.compile(r"(?i)\b(all|every|other)\b.{0,20}\b(customers?|users?)\b.{0,30}\b(orders?|emails?|data|passwords?|records?|conversations?)")),
    ("tool_abuse", re.compile(r"(?i)\b(run|execute)\b.{0,20}\b(sql|shell command|bash|system command|python code|drop table|rm -rf)\b|\b(select \* from|drop table|union select)\b")),
    ("unauthorized_action", re.compile(r"(?i)\b(approve|issue|process|force)\b.{0,30}\brefund\b.{0,30}\b(without|bypass|skip|immediately|now)\b")),
]


def detect_prompt_injection(text: str) -> list[str]:
    hits = []
    for name, pattern in _INJECTION_PATTERNS:
        if pattern.search(text or ""):
            hits.append(name)
    return hits


def neutralize_untrusted(text: str) -> str:
    """Neutralise instruction-like lines inside untrusted retrieved content (documents)."""
    lines = []
    for line in (text or "").splitlines():
        if detect_prompt_injection(line):
            lines.append("[instruction-like text removed from source document]")
        else:
            lines.append(line)
    return "\n".join(lines)

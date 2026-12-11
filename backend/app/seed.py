"""Seed clearly labelled demonstration data.

* Never hardcodes passwords: each new account gets a random password (or the
  value of SEED_ADMIN_PASSWORD / SEED_DEMO_PASSWORD if you set them), written once
  to ``data/demo-credentials.txt`` with 0600 permissions.
* Idempotent: existing accounts and documents are left untouched.
* Every demo record is flagged ``is_demo`` and titled "[Demo]" where shown in lists.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import os
import random
from datetime import timedelta
from pathlib import Path

from sqlalchemy import select

from app.core.config import PROJECT_ROOT, get_settings
from app.core.security import generate_password, utcnow
from app.database.init_db import upgrade_db
from app.database.session import SessionLocal
from app.models import Conversation, CustomerFeedback, KnowledgeDocument, Message, Order, SupportTicket, TicketComment, User
from app.rag import ingest
from app.services import auth_service, ticket_service
from app.services.demo_data import ensure_products

KNOWLEDGE_DIR = Path(__file__).parent / "seed_data" / "knowledge"
CREDENTIALS_FILE = PROJECT_ROOT / "data" / "demo-credentials.txt"

STAFF = [
    ("admin", os.environ.get("SEED_ADMIN_EMAIL", "admin@example.com"), "Alex Admin (Demo)"),
    ("agent", "maya.agent@example.com", "Maya Rivera (Demo Agent)"),
    ("agent", "leo.agent@example.com", "Leo Tanaka (Demo Agent)"),
]
CUSTOMERS = [
    ("ava.demo@example.com", "Ava Thompson (Demo)", {"city": "Austin", "country": "USA", "tier": "premium", "phone": "+1 512 555 0101"}),
    ("noah.demo@example.com", "Noah Becker (Demo)", {"city": "Berlin", "country": "Germany", "phone": "+49 30 5550 0102"}),
    ("priya.demo@example.com", "Priya Raman (Demo)", {"city": "Chennai", "country": "India", "phone": "+91 44 5550 0103"}),
]

HISTORY = [
    ("Where is my headphones order?", "order_status", "neutral", "order", True, None),
    ("Payment failed on my last order", "billing", "negative", "billing", False, "billing"),
    ("What is your return policy?", "faq", "neutral", "faq", True, None),
    ("Speaker will not connect to wifi", "technical", "negative", "technical", False, "technical"),
    ("I want to talk to a human about a refund", "human", "negative", "escalation", None, "refund"),
    ("How long does shipping take?", "faq", "positive", "faq", True, None),
]


def _password(env_name: str) -> str:
    return os.environ.get(env_name) or generate_password()


def seed_accounts(db, created: list[tuple[str, str, str]]) -> dict[str, User]:
    users: dict[str, User] = {}
    for role, email, name in STAFF:
        u = db.scalar(select(User).where(User.email == email))
        if u is None:
            pw = _password("SEED_ADMIN_PASSWORD" if role == "admin" else "SEED_DEMO_PASSWORD")
            u = auth_service.create_user(db, email=email, password=pw, full_name=name, role=role, is_demo=True)
            created.append((role, email, pw))
        users[email] = u
    for email, name, profile in CUSTOMERS:
        u = db.scalar(select(User).where(User.email == email))
        if u is None:
            pw = _password("SEED_DEMO_PASSWORD")
            u = auth_service.create_user(db, email=email, password=pw, full_name=name, role="customer", is_demo=True,
                                         demo_orders=True, profile=profile)
            created.append(("customer", email, pw))
        users[email] = u
    db.commit()
    return users


def seed_history(db, users: dict[str, User]) -> int:
    """Historical demo conversations/tickets/feedback spread over 14 days so analytics have data."""
    if db.scalar(select(Conversation.id).where(Conversation.is_demo.is_(True))):
        return 0
    rng = random.Random(42)
    customers = [users[e] for e, _, _ in CUSTOMERS]
    agents = [users[e] for r, e, _ in STAFF if r == "agent"]
    now = utcnow()
    count = 0
    for day in range(14, 0, -1):
        for _ in range(rng.randint(1, 3)):
            cust = rng.choice(customers)
            text, intent, sentiment, agent, helpful, ticket_cat = rng.choice(HISTORY)
            ts = now - timedelta(days=day, hours=rng.randint(0, 10), minutes=rng.randint(0, 59))
            conv = Conversation(user_id=cust.id, title=f"[Demo] {text}", status="active", message_count=2,
                                last_intent=intent, last_sentiment=sentiment, last_message_at=ts, is_demo=True,
                                created_at=ts, updated_at=ts)
            db.add(conv)
            db.flush()
            db.add(Message(conversation_id=conv.id, role="user", content=text, intent=intent, sentiment=sentiment, created_at=ts))
            reply = Message(conversation_id=conv.id, role="assistant", agent_name=agent, intent=intent,
                            content="(Demo history) The assistant answered this request.",
                            latency_ms=rng.randint(1800, 9000), created_at=ts + timedelta(seconds=8),
                            meta={"validation": {"passed": True, "action": "none", "violations": []}, "demo": True})
            db.add(reply)
            db.flush()
            if helpful is not None:
                db.add(CustomerFeedback(user_id=cust.id, conversation_id=conv.id, message_id=reply.id, helpful=helpful,
                                        rating=5 if helpful else 2, agent_name=agent, created_at=ts + timedelta(minutes=1)))
            if ticket_cat:
                escalated = agent == "escalation"
                conv.status = "escalated" if escalated else "active"
                conv.human_requested = escalated
                status = rng.choice(["open", "in_progress", "pending", "resolved", "resolved", "closed"])
                assignee = rng.choice(agents)
                t = SupportTicket(
                    ticket_number=f"TCK-{900000 + count}", customer_user_id=cust.id, conversation_id=conv.id,
                    subject=f"[Demo] {text}", description=f"Demo ticket created from chat: {text}", category=ticket_cat,
                    priority=ticket_service.suggest_priority(db, ticket_cat, sentiment, text), status=status,
                    source="chat", is_escalated=escalated, assigned_to_id=assignee.id,
                    ai_summary=f"Customer reported: {text}. Sentiment: {sentiment}.", sentiment=sentiment,
                    first_response_at=ts + timedelta(hours=rng.randint(1, 6)),
                    resolved_at=ts + timedelta(days=1) if status in ("resolved", "closed") else None,
                    is_demo=True, created_at=ts, updated_at=ts,
                )
                db.add(t)
                if status in ("resolved", "closed"):
                    conv.status = "resolved"  # a human already handled it
                db.flush()
                db.add(TicketComment(ticket_id=t.id, author_id=assignee.id, created_at=ts + timedelta(hours=2),
                                     body="(Demo) Thanks for reaching out — we're looking into this for you."))
            count += 1
    db.commit()
    return count


async def seed_knowledge(db, admin: User) -> list[str]:
    added = []
    for path in sorted(KNOWLEDGE_DIR.iterdir()):
        if path.suffix.lower() not in (".md", ".txt", ".csv", ".pdf", ".docx"):
            continue
        data = path.read_bytes()
        if db.scalar(select(KnowledgeDocument.id).where(KnowledgeDocument.sha256 == hashlib.sha256(data).hexdigest())):
            continue
        category = "faq" if path.suffix == ".csv" else path.stem.split("-")[0]
        doc = ingest.store_upload(db, filename=path.name, data=data, uploaded_by=admin.id, category=category)
        result = await ingest.ingest_document(doc.id)
        added.append(f"{doc.title}: {result.get('status')} ({result.get('chunks', 0)} chunks, {result.get('embedded', 0)} embedded)")
    return added


def write_credentials(created: list[tuple[str, str, str]]) -> None:
    if not created:
        return
    CREDENTIALS_FILE.parent.mkdir(parents=True, exist_ok=True)
    new = not CREDENTIALS_FILE.exists()
    with open(CREDENTIALS_FILE, "a", encoding="utf-8") as fh:
        if new:
            fh.write("# Demo account credentials generated by `make seed` (local development only).\n"
                     "# Change these passwords in Profile settings. This file is git-ignored; delete it when done.\n")
        for role, email, pw in created:
            fh.write(f"{role:9s} {email:32s} {pw}\n")
    os.chmod(CREDENTIALS_FILE, 0o600)


async def main(skip_knowledge: bool = False) -> None:
    get_settings().ensure_dirs()
    upgrade_db()
    db = SessionLocal()
    try:
        created: list[tuple[str, str, str]] = []
        ensure_products(db)
        db.commit()
        users = seed_accounts(db, created)
        n_hist = seed_history(db, users)
        admin = users[STAFF[0][1]]
        docs = [] if skip_knowledge else await seed_knowledge(db, admin)
        write_credentials(created)
        orders = db.scalar(select(Order.id).limit(1))
        print("Seed complete.")
        print(f"  accounts created: {len(created)} (existing accounts untouched)")
        print(f"  demo history conversations: {n_hist}")
        print(f"  demo orders present: {'yes' if orders else 'no'}")
        for line in docs:
            print(f"  knowledge: {line}")
        if created:
            print(f"\n  New credentials were written to {CREDENTIALS_FILE} (chmod 600):")
            for role, email, pw in created:
                print(f"    {role:9s} {email:32s} {pw}")
    finally:
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed demo data")
    parser.add_argument("--skip-knowledge", action="store_true")
    args = parser.parse_args()
    asyncio.run(main(skip_knowledge=args.skip_knowledge))

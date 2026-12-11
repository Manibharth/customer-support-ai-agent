"""Dashboard metrics and reports -- every number is computed from database records."""
from __future__ import annotations

import csv
import io
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy import and_, case, func, select
from sqlalchemy.orm import Session

from app.core.security import utcnow
from app.models import (
    AIAgentLog,
    Conversation,
    CustomerFeedback,
    KnowledgeDocument,
    Message,
    RefundRequest,
    Role,
    SupportTicket,
    User,
)


def resolve_range(start: date | None, end: date | None, default_days: int = 30) -> tuple[datetime, datetime]:
    end_dt = datetime.combine(end, datetime.max.time()) if end else utcnow()
    start_dt = datetime.combine(start, datetime.min.time()) if start else (end_dt - timedelta(days=default_days - 1)).replace(
        hour=0, minute=0, second=0, microsecond=0)
    if start_dt > end_dt:
        start_dt, end_dt = end_dt, start_dt
    if (end_dt - start_dt).days > 366:
        start_dt = end_dt - timedelta(days=366)
    return start_dt, end_dt


def _pct(a: float, b: float) -> float:
    return round(100.0 * a / b, 1) if b else 0.0


def dashboard(db: Session, start: datetime, end: datetime) -> dict:
    in_range = lambda col: and_(col >= start, col <= end)  # noqa: E731

    total_customers = db.scalar(select(func.count(User.id)).join(Role).where(Role.name == "customer")) or 0
    new_customers = db.scalar(select(func.count(User.id)).join(Role).where(Role.name == "customer",
                                                                           in_range(User.created_at))) or 0
    conv_rows = db.execute(select(Conversation.id, Conversation.status, Conversation.human_requested)
                           .where(in_range(Conversation.created_at))).all()
    total_convs = len(conv_rows)
    conv_ids = [r[0] for r in conv_rows]
    with_ticket = set(db.scalars(select(SupportTicket.conversation_id).where(SupportTicket.conversation_id.in_(conv_ids))))
    answered = set(db.scalars(select(Message.conversation_id).where(Message.conversation_id.in_(conv_ids),
                                                                    Message.role == "assistant").distinct()))
    escalated = sum(1 for r in conv_rows if r[1] == "escalated" or r[2])
    ai_resolved = sum(1 for r in conv_rows if r[0] in answered and r[0] not in with_ticket and r[1] != "escalated" and not r[2])

    ticket_status = dict(db.execute(select(SupportTicket.status, func.count()).group_by(SupportTicket.status)).all())
    resolved_in_range = db.scalar(select(func.count(SupportTicket.id)).where(
        SupportTicket.status.in_(("resolved", "closed")), in_range(func.coalesce(SupportTicket.resolved_at, SupportTicket.updated_at)))) or 0
    priority_dist = dict(db.execute(select(SupportTicket.priority, func.count()).where(in_range(SupportTicket.created_at))
                                    .group_by(SupportTicket.priority)).all())
    category_dist = dict(db.execute(select(SupportTicket.category, func.count()).where(in_range(SupportTicket.created_at))
                                    .group_by(SupportTicket.category)).all())
    tickets_in_range = sum(priority_dist.values())

    avg_latency = db.scalar(select(func.avg(Message.latency_ms)).where(Message.role == "assistant",
                                                                        Message.latency_ms.isnot(None),
                                                                        in_range(Message.created_at)))
    first_resp = db.execute(select(SupportTicket.created_at, SupportTicket.first_response_at).where(
        SupportTicket.first_response_at.isnot(None), in_range(SupportTicket.created_at))).all()
    avg_first_response_h = round(sum((b - a).total_seconds() for a, b in first_resp) / len(first_resp) / 3600, 2) if first_resp else None

    fb = db.execute(select(CustomerFeedback.helpful, CustomerFeedback.rating).where(in_range(CustomerFeedback.created_at))).all()
    positive = sum(1 for h, r in fb if h is True or (r is not None and r >= 4))
    ratings = [r for _, r in fb if r is not None]

    days = (end.date() - start.date()).days + 1
    daily = {(start.date() + timedelta(days=i)).isoformat(): {"conversations": 0, "messages": 0, "tickets": 0, "escalations": 0}
             for i in range(days)}
    for d, n in db.execute(select(func.date(Conversation.created_at), func.count()).where(in_range(Conversation.created_at))
                           .group_by(func.date(Conversation.created_at))).all():
        if str(d) in daily:
            daily[str(d)]["conversations"] = n
    for d, n in db.execute(select(func.date(Message.created_at), func.count()).where(in_range(Message.created_at))
                           .group_by(func.date(Message.created_at))).all():
        if str(d) in daily:
            daily[str(d)]["messages"] = n
    for d, n, esc in db.execute(select(func.date(SupportTicket.created_at), func.count(),
                                       func.sum(case((SupportTicket.is_escalated.is_(True), 1), else_=0)))
                                .where(in_range(SupportTicket.created_at)).group_by(func.date(SupportTicket.created_at))).all():
        if str(d) in daily:
            daily[str(d)]["tickets"], daily[str(d)]["escalations"] = n, int(esc or 0)

    pending_refunds = db.scalar(select(func.count(RefundRequest.id)).where(RefundRequest.status == "pending")) or 0
    return {
        "range": {"start": start.isoformat(), "end": end.isoformat()},
        "totals": {
            "total_customers": total_customers, "new_customers": new_customers, "total_conversations": total_convs,
            "open_tickets": ticket_status.get("open", 0) + ticket_status.get("in_progress", 0),
            "pending_tickets": ticket_status.get("pending", 0),
            "resolved_tickets": ticket_status.get("resolved", 0) + ticket_status.get("closed", 0),
            "resolved_in_range": resolved_in_range, "tickets_in_range": tickets_in_range,
            "ai_resolution_rate": _pct(ai_resolved, len(answered)),
            "human_escalation_rate": _pct(escalated, total_convs),
            "avg_response_time_ms": int(avg_latency) if avg_latency else None,
            "avg_first_human_response_hours": avg_first_response_h,
            "csat_score": _pct(positive, len(fb)) if fb else None, "feedback_count": len(fb),
            "avg_rating": round(sum(ratings) / len(ratings), 2) if ratings else None,
            "pending_refunds": pending_refunds,
        },
        "daily_volume": [{"date": k, **v} for k, v in daily.items()],
        "ticket_priority": [{"priority": p, "count": priority_dist.get(p, 0)} for p in ("low", "medium", "high", "urgent")],
        "ticket_status": [{"status": s, "count": ticket_status.get(s, 0)} for s in ("open", "in_progress", "pending", "resolved", "closed")],
        "ticket_category": [{"category": k, "count": v} for k, v in sorted(category_dist.items(), key=lambda x: -x[1])],
    }


def agent_performance(db: Session, start: datetime, end: datetime) -> list[dict]:
    rows = db.execute(select(AIAgentLog.agent_name, func.count(), func.avg(AIAgentLog.latency_ms),
                             func.sum(case((AIAgentLog.status == "error", 1), else_=0)),
                             func.sum(case((AIAgentLog.status == "denied", 1), else_=0)),
                             func.sum(case((AIAgentLog.status == "flagged", 1), else_=0)))
                      .where(AIAgentLog.created_at >= start, AIAgentLog.created_at <= end)
                      .group_by(AIAgentLog.agent_name)).all()
    responses = dict(db.execute(select(Message.agent_name, func.count()).where(
        Message.role == "assistant", Message.created_at >= start, Message.created_at <= end).group_by(Message.agent_name)).all())
    fb = db.execute(select(CustomerFeedback.agent_name, CustomerFeedback.helpful, CustomerFeedback.rating)
                    .where(CustomerFeedback.created_at >= start, CustomerFeedback.created_at <= end)).all()
    fb_stats: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for name, helpful, rating in fb:
        if name:
            fb_stats[name][1] += 1
            if helpful is True or (rating or 0) >= 4:
                fb_stats[name][0] += 1
    out = []
    for name, n, avg, errors, denied, flagged in rows:
        pos, tot = fb_stats.get(name, [0, 0])
        out.append({"agent": name, "steps": n, "responses": responses.get(name, 0),
                    "avg_latency_ms": int(avg) if avg else None, "errors": int(errors or 0), "denied": int(denied or 0),
                    "flagged": int(flagged or 0), "success_rate": _pct(n - (errors or 0) - (denied or 0), n),
                    "positive_feedback_rate": _pct(pos, tot) if tot else None, "feedback_count": tot})
    return sorted(out, key=lambda x: -x["steps"])


def knowledge_stats(db: Session, start: datetime, end: datetime) -> dict:
    logs = db.execute(select(AIAgentLog.status, AIAgentLog.output_summary, AIAgentLog.latency_ms).where(
        AIAgentLog.tool_name == "search_knowledge_base", AIAgentLog.created_at >= start, AIAgentLog.created_at <= end)).all()
    total = len(logs)
    with_hits = sum(1 for _, o, _ in logs if isinstance(o, dict) and (o.get("hit_count") or 0) > 0)
    scores = [float(o["top_score"]) for _, o, _ in logs if isinstance(o, dict) and o.get("top_score")]
    latencies = [lat for _, _, lat in logs if lat is not None]
    cited: Counter = Counter()
    for (citations,) in db.execute(select(Message.citations).where(Message.role == "assistant", Message.citations.isnot(None),
                                                                   Message.created_at >= start, Message.created_at <= end)).all():
        for c in citations or []:
            if isinstance(c, dict) and c.get("title"):
                cited[c["title"]] += 1
    docs = dict(db.execute(select(KnowledgeDocument.status, func.count()).group_by(KnowledgeDocument.status)).all())
    return {"searches": total, "searches_with_results": with_hits, "hit_rate": _pct(with_hits, total),
            "avg_top_score": round(sum(scores) / len(scores), 3) if scores else None,
            "avg_latency_ms": int(sum(latencies) / len(latencies)) if latencies else None,
            "top_documents": [{"title": t, "citations": n} for t, n in cited.most_common(8)],
            "documents_by_status": docs}


def intent_sentiment(db: Session, start: datetime, end: datetime) -> dict:
    base = (Message.role == "user", Message.created_at >= start, Message.created_at <= end)
    intents = db.execute(select(Message.intent, func.count()).where(*base, Message.intent.isnot(None)).group_by(Message.intent)).all()
    sentiments = db.execute(select(Message.sentiment, func.count()).where(*base, Message.sentiment.isnot(None)).group_by(Message.sentiment)).all()
    return {"intents": [{"intent": i, "count": n} for i, n in sorted(intents, key=lambda x: -x[1])],
            "sentiment": [{"sentiment": s, "count": n} for s, n in sentiments]}


def _safe(v) -> str:
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s  # CSV/formula injection guard


def export_csv(db: Session, report: str, start: datetime, end: datetime) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    if report == "tickets":
        w.writerow(["ticket_number", "subject", "category", "priority", "status", "escalated", "customer_email",
                    "assignee", "created_at", "first_response_at", "resolved_at"])
        for t in db.scalars(select(SupportTicket).where(SupportTicket.created_at >= start, SupportTicket.created_at <= end)
                            .order_by(SupportTicket.created_at)).unique():
            w.writerow([_safe(x) for x in (t.ticket_number, t.subject, t.category, t.priority, t.status, t.is_escalated,
                                           t.customer.email if t.customer else "", t.assignee.full_name if t.assignee else "",
                                           t.created_at, t.first_response_at, t.resolved_at)])
    elif report == "conversations":
        w.writerow(["conversation_id", "title", "status", "messages", "last_intent", "last_sentiment", "human_requested", "created_at"])
        for c in db.scalars(select(Conversation).where(Conversation.created_at >= start, Conversation.created_at <= end)
                            .order_by(Conversation.created_at)):
            w.writerow([_safe(x) for x in (c.id, c.title, c.status, c.message_count, c.last_intent, c.last_sentiment,
                                           c.human_requested, c.created_at)])
    elif report == "daily_volume":
        data = dashboard(db, start, end)["daily_volume"]
        w.writerow(["date", "conversations", "messages", "tickets", "escalations"])
        for d in data:
            w.writerow([d["date"], d["conversations"], d["messages"], d["tickets"], d["escalations"]])
    elif report == "agent_performance":
        w.writerow(["agent", "steps", "responses", "avg_latency_ms", "errors", "denied", "flagged", "success_rate",
                    "positive_feedback_rate", "feedback_count"])
        for a in agent_performance(db, start, end):
            w.writerow([a[k] for k in ("agent", "steps", "responses", "avg_latency_ms", "errors", "denied", "flagged",
                                       "success_rate", "positive_feedback_rate", "feedback_count")])
    elif report == "feedback":
        w.writerow(["created_at", "agent", "helpful", "rating", "comment", "conversation_id"])
        for f in db.scalars(select(CustomerFeedback).where(CustomerFeedback.created_at >= start, CustomerFeedback.created_at <= end)):
            w.writerow([_safe(x) for x in (f.created_at, f.agent_name, f.helpful, f.rating, f.comment, f.conversation_id)])
    else:
        raise ValueError("unknown report")
    return buf.getvalue()

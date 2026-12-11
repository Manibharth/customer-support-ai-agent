# Architecture

## System overview

```
 Browser (React + TS + Tailwind, :5173)
   │  fetch /api/v1/* (Vite dev proxy → same origin) · SSE via fetch streams
   ▼
 FastAPI (:8000, bound to 127.0.0.1)
   ├─ middleware: request-id · security headers · rate limiting · CORS allowlist
   ├─ api/v1: auth · chat · conversations · tickets · knowledge · orders/invoices/refunds · admin · system
   ├─ services: auth · chat · ticket · commerce · conversation memory · analytics · settings · audit
   ├─ agents: LangGraph graph · classifier · validator · prompts · Ollama client
   ├─ tools: 13 secure, typed, audited tools (the ONLY way agents touch data)
   └─ rag: extract → chunk → embed → Chroma + SQLite FTS5 → hybrid retrieval
   │                         │                          │
   ▼                         ▼                          ▼
 SQLite (WAL, FKs)      ChromaDB (persistent,       Ollama (:11434)
 via SQLAlchemy +       cosine, embeddings from     qwen2.5:3b (chat)
 Alembic migrations     nomic-embed-text)           nomic-embed-text (768-d)
```

## Request lifecycle for a chat message

1. **API layer.** The JWT is verified (`get_current_user`); a conversation is created or loaded *only if it belongs to the user* (foreign ids look like 404s). The message is cleaned (control chars, length), card numbers and secrets are redacted, and it is stored.
2. **LangGraph run** (`app/agents/graph.py`), in its own asyncio task so a browser disconnect never loses the reply:
   - `guard`: prompt-injection heuristics; flagged attempts are audited (`security.prompt_injection_detected`).
   - `memory`: rolling conversation summary plus the last `ai.context_messages` turns (each trimmed). The full history is never sent to the model.
   - `classify`: rule-based intent + entities (order and ticket numbers, amounts); LLM JSON-schema fallback only when confidence < 0.7; lexicon sentiment, optionally refined by the LLM.
   - `supervisor`: maps intent → specialist, honours admin-disabled agents, enforces `agents.max_iterations` and a visited-set loop guard; serious injection attempts go to the general agent's refusal.
   - **Specialists** call tools with a `ToolContext` built from the JWT. They produce `facts`, `kb_hits`, `citations`, `actions` (UI buttons) and a deterministic `draft`.
   - `generate`: streams from Ollama with the draft and facts as grounding. Action confirmations (tickets, escalations, refunds) use the draft verbatim. If Ollama fails, the draft is used and the message is marked `degraded`.
   - `validate`: grounding, privacy, tone, unauthorized-action and prompt-leak checks. On a serious violation the reply is replaced by the verified draft. Repeated frustration *offers* a human; sentiment alone never escalates.
3. **Persistence.** The assistant message is saved with agent, intent, sentiment, latency, citations, actions and validation report; the conversation's last intent and sentiment are updated. Every node writes `ai_agent_logs`.
4. **Streaming.** SSE events: `meta` → `status` (stage text for the typing indicator) → `token`… → optional `replace` → `done` (or `error`).

## Agents

| Agent | Responsibility | Tools |
|---|---|---|
| Supervisor | intent, routing, loop/iteration limits | (none) |
| FAQ | answer from KB with citations, refuse to guess | search_knowledge_base |
| Order | status, shipping, tracking; never invents data | get_order_status, get_customer_orders |
| Billing | invoices, payment status, detects failed/overdue/duplicate charges | get_invoice_details, search_knowledge_base |
| Refund | policy-based eligibility, explicit confirmation, pending requests | check_refund_eligibility, create_refund_request, get_customer_orders |
| Technical | step-by-step troubleshooting, follow-up question, ticket offer | search_knowledge_base |
| Sentiment | lexicon + optional LLM label; offers human on repeated frustration | (none) |
| Ticket | create tickets (category, priority, summary), report status | create_support_ticket, get_ticket_status |
| Escalation | hand-off with summary, least-loaded assignment, notification | escalate_to_human |
| Validation | grounding, privacy, tone, unauthorized actions | (none) |
| General | greetings, out-of-scope requests, injection refusals | search_knowledge_base |

## Secure tool layer (`app/tools/base.py`)
Each tool declares a Pydantic input schema, allowed roles, whether it mutates data, and a timeout.
`invoke_tool` performs: authentication (context present) → role check → input validation → run in
a worker thread with its own DB session and timeout → structured `ToolResult` → `ai_agent_logs`
entry (redacted) → `audit_logs` entry for mutating or denied calls. Customers are always scoped to
themselves; ids for other customers' data are reported as "not found". The model never chooses
user ids and has no SQL, shell or filesystem access.

## RAG
- **Formats:** PDF (per-page text, magic-byte check), DOCX (headings + tables), CSV (header: value rows), TXT, Markdown.
- **Pipeline:** validate (type, size ≤ 10 MB, magic bytes, SHA-256 duplicate detection) → extract → clean → structure-aware chunking (~700 tokens, ~100 overlap, section tracking) → embeddings (`search_document:` prefix) in batches of 16 → Chroma upsert + `document_chunks` rows (FTS5 kept in sync by triggers).
- **Retrieval:** query embedding (`search_query:` prefix) → cosine candidates (k×3) + FTS5 BM25 candidates → reciprocal-rank fusion → absolute threshold (0.6 by default, tuned on the seed corpus: relevant ≥ 0.68, unrelated ≤ 0.60) → relative cut-off (top − 0.12) → top-k (≤ 8). Keyword-only search is used automatically if embeddings are unavailable.
- **Untrusted content:** instruction-like lines in retrieved chunks are neutralised before they reach the prompt, and the system prompt marks excerpts as data.
- **Lifecycle:** ingestion status (pending → processing → indexed/partial/failed), reindex (one or all, sequential to protect the M1), delete (file + chunks + vectors), publish toggle.

## Security controls
Argon2id hashing (OWASP parameters, rehash on login), 15-min JWT access tokens held in memory only,
7-day opaque refresh tokens (SHA-256 hashed at rest) in an httpOnly SameSite=Strict cookie scoped to
`/api/v1/auth`, rotation with family-wide revocation on reuse (15 s multi-tab grace), double-submit
CSRF token for cookie-based refresh/logout, hashed long-lived API keys (`X-API-Key`, read/write scopes,
expiry, revocation, barred from account and security operations), account lockout (5 failures → 15 min), timing-safe
unknown-user handling, RBAC (customer/agent/admin), per-IP rate limits, CORS allowlist, security
headers (CSP on API responses, nosniff, frame deny), upload type/size/magic checks, parameterised
SQL only (SQLAlchemy), sanitized Markdown rendering (no raw HTML), redaction in logs and messages,
CSV formula-injection guard, explicit `confirm=true` for destructive or financial actions,
services bound to `127.0.0.1`, secrets only in env vars.

## Scalability path
- **PostgreSQL:** change `DATABASE_URL` and replace the FTS5 migration with a `tsvector` + GIN index (the keyword retriever is isolated in `rag/retriever.keyword_search`).
- **Multiple workers:** move the in-memory rate limiter and settings cache to Redis; run Chroma as a server (`chromadb.HttpClient`).
- **Bigger models:** switch `ai.model` to e.g. `qwen2.5:7b`/`14b` (settings UI). The rules-first design still applies, and LLM classification can take over more routing.
- **Background jobs:** move ingestion and summaries to a task queue (RQ/Celery/Arq).
- **Real commerce:** replace `commerce_service` with adapters to the order/payment systems while keeping the same tool contracts.
- **Observability:** export `ai_agent_logs` and access logs to OpenTelemetry.

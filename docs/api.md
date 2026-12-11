# REST API (v1)

Base URL: `http://localhost:8000/api/v1`. Interactive docs: **http://localhost:8000/docs**
(click *Authorize* and paste an `access_token`). All responses are JSON. Errors use one envelope:

```json
{ "error": { "code": "not_found", "message": "Order not found.", "details": null, "request_id": "…" } }
```

**Authentication:** either `Authorization: Bearer <access_token>` (from `/auth/login`, 15 min) or
`X-API-Key: csa_…` (a long-lived key created by an admin; see below). An API key acts as its owner
account; read-only keys may only use GET/HEAD/OPTIONS (`403 insufficient_scope` otherwise), and no
key may call the endpoints marked *interactive* (`403 api_key_not_allowed`).

Lists are paginated with `?page=1&page_size=20` (max 100) and return
`{ items, total, page, page_size, pages }`. Roles: **C** = customer, **A** = support agent,
**Ad** = administrator. Sensitive or destructive actions require `confirm: true` (body) or
`?confirm=true` (query).

## Authentication
| Method | Path | Who | Notes |
|---|---|---|---|
| POST | `/auth/register` | public | `{email, password, full_name}` → 201 tokens; creates a customer + demo orders |
| POST | `/auth/login` | public | `{email, password}`; sets httpOnly refresh cookie + CSRF cookie. `?body_tokens=true` also returns `refresh_token` (API clients) |
| POST | `/auth/refresh` | public | cookie + `X-CSRF-Token` header, or `{refresh_token}`; rotates the token |
| POST | `/auth/logout` | public | revokes the token family |
| GET | `/auth/me` | any | current user |
| PATCH | `/auth/me` | any (interactive) | profile fields |
| POST | `/auth/change-password` | any (interactive) | revokes all sessions |

## Chat & conversations
| Method | Path | Who | Notes |
|---|---|---|---|
| POST | `/chat/messages` | C | `{message, conversation_id?, attachment_ids?, regenerate?}` → full reply |
| POST | `/chat/stream` | C | same body; `text/event-stream` with `meta`, `status`, `token`, `replace`, `done`, `error` |
| POST | `/chat/attachments` | any | multipart `file` (PNG/JPG/WEBP/PDF/TXT ≤ 5 MB) |
| GET | `/chat/attachments/{id}` | owner/staff | download |
| POST | `/chat/feedback` | C | `{message_id, helpful?, rating?, comment?}` |
| POST | `/chat/escalate` | C | `{conversation_id, reason?}` → ticket + assignment |
| GET | `/conversations` | C | own conversations; `q` searches titles and messages; `status` |
| GET | `/conversations/{id}` | owner/staff | includes messages (and linked tickets for staff) |
| DELETE | `/conversations/{id}?confirm=true` | owner/Ad | permanent |
| POST | `/conversations/{id}/agent-reply` | A, Ad | `{content, close?}` human reply inside the chat |

## Tickets
| Method | Path | Who | Notes |
|---|---|---|---|
| POST | `/tickets` | C (own), A/Ad (`customer_user_id`) | `{subject, description, category, priority?, order_number?, conversation_id?}` |
| GET | `/tickets` | C (own), A/Ad (all) | filters: `status, priority, category, assigned_to (me/unassigned/id), escalated, q`; `sort` |
| GET | `/tickets/{id}` | owner/staff | comments (internal notes for staff only) + assignment history |
| PATCH | `/tickets/{id}` | C: status open/closed only; A/Ad: status, priority, category, subject | |
| POST | `/tickets/{id}/comments` | owner/staff | `{body, is_internal}` (internal: staff only) |
| POST | `/tickets/{id}/assign` | A, Ad | `{assignee_id, note?}` |

## Knowledge base
| Method | Path | Who | Notes |
|---|---|---|---|
| POST | `/knowledge/upload` | Ad | multipart `file`, `title?`, `category?`, `is_published?` → 202, indexed in background |
| GET | `/knowledge/documents` | any (customers see published only) | `q, status, category` |
| GET | `/knowledge/documents/{id}` | any | document + chunks |
| PATCH | `/knowledge/documents/{id}` | Ad | title, category, publication |
| POST | `/knowledge/search` | any | `{query, top_k?}` hybrid search with scores |
| POST | `/knowledge/reindex` | Ad | `{document_id?}` (all when omitted) |
| DELETE | `/knowledge/documents/{id}?confirm=true` | Ad | file + chunks + vectors |
| GET | `/knowledge/stats` | A, Ad | documents, chunks, embedded, vectors |

## Orders & billing (demo data)
| Method | Path | Who | Notes |
|---|---|---|---|
| GET | `/orders` | C (own), A/Ad (all) | `status, q, customer_user_id` |
| GET | `/orders/{id}` | owner/staff | items, invoice, refund eligibility, refunds |
| PATCH | `/orders/{id}` | A, Ad | `{status}` (audited) |
| GET | `/invoices` | C (own), A/Ad | plus `issues` (failed/overdue/duplicate) |
| POST | `/refunds` | C | `{order_id or order_number, reason, amount?, confirm: true}` → pending request |
| GET | `/refunds` | C (own), A/Ad | `status` |
| PATCH | `/refunds/{id}` | A, Ad | `{decision: approved/rejected, note?, confirm: true}` (status only; no money moves) |

## Administration
| Method | Path | Who |
|---|---|---|
| GET | `/admin/dashboard?start&end` | A, Ad |
| GET | `/admin/analytics?start&end` | A, Ad |
| GET | `/admin/reports/export?report=tickets\|conversations\|daily_volume\|agent_performance\|feedback&start&end` | A, Ad |
| GET | `/admin/customers`, `/admin/customers/{user_id}` | A, Ad |
| GET | `/admin/conversations` (live monitor), `/admin/inbox`, `/admin/staff` | A, Ad |
| GET | `/admin/agents` (AI agent config, performance and tool catalogue) | A, Ad |
| GET / PATCH | `/admin/settings` (`{changes: {key: value}}`, validated) | GET A/Ad, PATCH Ad (interactive) |
| GET | `/admin/logs?type=audit\|agent&q&status` | Ad |
| GET / POST / PATCH | `/admin/users`, `/admin/users/{id}` (`{role?, is_active?, confirm: true}`) | Ad (POST/PATCH interactive) |
| GET | `/admin/api-keys?status=active\|revoked\|all` | Ad (interactive); secrets are never returned |
| POST | `/admin/api-keys` `{name, user_id?, access: read\|read_write, expires_in_days?: 1–730 \| null}` | Ad (interactive); response includes `key` **once** |
| DELETE | `/admin/api-keys/{id}?confirm=true` | Ad (interactive); revokes immediately |

## System
| Method | Path | Notes |
|---|---|---|
| GET | `/health` | liveness |
| GET | `/ready` | database, vector store and Ollama checks; `status` ready/degraded |
| GET | `/models` | installed Ollama models + configured chat/embedding models |
| GET | `/notifications`, `/notifications/unread-count` | current user's notifications |
| POST | `/notifications/{id}/read`, `/notifications/read-all` | |
| GET | `/search?q=` | role-scoped global search |

Rate limits (per client IP per minute, configurable): auth 20, chat 30, everything else 600 → `429` with `Retry-After`.

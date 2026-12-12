# Customer Support AI Agent (Lumora Support)

A complete, local, production-style AI customer-support platform for **macOS on Apple Silicon**.
Customers chat with a multi-agent assistant that answers from **their real account data** and a
**RAG knowledge base with citations**; anything it can't solve becomes a ticket for human agents,
who work from an admin dashboard with live analytics.

Everything runs on your machine: **FastAPI + LangGraph + Ollama (`qwen2.5:3b`) + ChromaDB +
SQLite**, with a **React + TypeScript + Tailwind** frontend. No paid or cloud AI API is used, ever.

> All orders, invoices, payments and customers are **clearly labelled demonstration data**.
> Refund "approval" only changes a status field. No real money moves anywhere in this app.

---

## Quick start

```bash
make setup     # venv + deps, generates backend/.env with a random SECRET_KEY, pulls Ollama models, migrates DB
make seed      # demo accounts (random passwords → data/demo-credentials.txt), demo orders, knowledge base
make start     # backend :8000 + frontend :5173 (refuses to touch ports owned by other programs)
make test      # backend unit tests (mock LLM) + frontend unit tests + type-check/build
make stop
```

| What | URL |
|---|---|
| Web app | http://localhost:5173 |
| Backend API | http://localhost:8000 |
| Swagger / OpenAPI | http://localhost:8000/docs |
| Ollama | http://127.0.0.1:11434 |

More commands: `make test-integration` (tests against the real local model), `make test-e2e`
(Playwright; needs `make start`), `make create-admin`, `make status`, `make lock`.

### Requirements
macOS (Apple Silicon), Python 3.11–3.13 (3.12 recommended), Node.js 20+, and
[Ollama](https://ollama.com) with `qwen2.5:3b` and `nomic-embed-text` (`make setup` pulls them).
Docker is not required. Nothing is installed system-wide and `sudo` is never used.

---

## Accounts

`make seed` creates one administrator, two support agents and three demo customers. Passwords are
**generated randomly** (never hard-coded) and written once to `data/demo-credentials.txt`
(`chmod 600`, git-ignored). To choose them yourself, export `SEED_ADMIN_PASSWORD` /
`SEED_DEMO_PASSWORD` before seeding.

**Secure administrator setup**
1. Run `make create-admin`: it prompts for e-mail, name and password (typed with `getpass`, never stored in a file).
2. Sign in, then go to **Users & Roles** and deactivate or re-role the seeded `admin@example.com` account if you don't need it.
3. Delete `data/demo-credentials.txt` once you've changed or noted the demo passwords.
4. Keep `backend/.env` private. It contains `SECRET_KEY`, which signs access tokens. Rotating it invalidates current access tokens, but signed-in browsers continue through their refresh tokens; to force everyone out, deactivate and reactivate accounts or change passwords.

New customers can self-register at `/register`. Each new account gets five demo orders
(processing, shipped, delivered recently, delivered 68 days ago, cancelled with a failed payment) so every agent can be exercised.

---

## What's inside

**Customer app**: landing page, registration/login, dashboard, streaming AI chat (citations,
copy, regenerate, 👍/👎 feedback, attachments, suggested questions, "Talk to a human"),
conversation history with search, ticket creation and tracking, orders with a timeline and refund
form, refund requests, knowledge base with search, profile and password settings.

**Admin / support app**: overview metrics and charts, human support inbox, live conversation
monitor with in-chat agent replies, customers (360° view), ticket management (filters, sorting,
assignment, internal notes, resolve), orders, refund review (approve/reject with confirmation),
knowledge base management (drag-and-drop upload, publish, reindex, delete, retrieval tester),
AI agent and model configuration, analytics with date filters and CSV export, users and roles,
system and audit logs, API keys for integrations, application settings.

**UX**: collapsible sidebar, global search (⌘K), notification center, light/dark mode, responsive
layouts, skeletons, empty and error states, toasts, confirmation dialogs, pagination, filtering and sorting.

### Colour & design system
Colours follow the *Premium Website Colour Combos* guide. All **10 combos** ship as themes, each with a
light and a dark mode, and admins pick one under **Settings → Website colour palette**; it applies
to every visitor. The default is **Combo 03 · Monochrome Noir** (white background, Ink `#111111` text and buttons,
Steel Grey secondary text, Mist `#E5E5E5` lines): minimal and editorial, with no accent colour.

- **60 / 30 / 10:** the background colour fills the page, the text colour carries headings and body text, and the accent is reserved for things you can click (buttons, links, the active nav item). The support colour (5%) is used for cards, borders and dividers.
- **Softer contrast:** off-white backgrounds and deep coloured text instead of pure black on pure white, and off-white headings in dark mode.
- **One button style:** one accent per palette, with the guide's button-text colour (white or `#111111`).
- **No decorative gradients:** a soft accent glow sits behind key visuals (the hero chat preview, banners); everything else is flat.
- **Accessibility:** `scripts/generate_palettes.py` builds every colour scale from the guide's hex codes and fails if any text/background or button pair drops below **WCAG AA 4.5:1** in either mode. Run `make palettes` after editing a palette. Where a guide colour is too light for small text (e.g. gold links), only the link shade is darkened; buttons keep the exact guide colour.

How it works: Tailwind's `indigo` (accent), `slate` (neutrals/text) and `navy` (dark surfaces) scales
are remapped to CSS variables in `frontend/src/styles/palettes.css`, so components don't hard-code colours.
The design is original; no proprietary templates or branding were copied.

---

## How the AI works (short version, more in [docs/architecture.md](docs/architecture.md))

```
message → guard (validate, redact, injection check) → memory (summary + last N turns)
        → classify (rules first, LLM JSON fallback) + sentiment → supervisor (routing, loop guard)
        → specialist agent (FAQ · Order · Billing · Refund · Technical · Ticket · Escalation · General)
             └─ calls secure tools / hybrid RAG with the *authenticated* user's scope
        → generate (Ollama, streamed) → validate (grounding, privacy, tone, unauthorized actions)
        → persist + log → SSE to the browser
```

Design choices for a small local model:
- **Deterministic routing first.** Regex/rule intent classification handles common requests instantly; the LLM is only asked (with a strict JSON schema + Pydantic validation) when rules are unsure.
- **Facts come from tools, never from the model.** Each specialist builds a verified *draft* from tool output. The LLM rephrases it; if Ollama is down, the draft is used directly.
- **Every reply is validated.** Order, ticket, refund, invoice and tracking numbers, money amounts and dates must appear in verified data; claims like "I've processed your refund" are blocked; unknown e-mails and card numbers are redacted. On violation the verified draft replaces the reply.
- **Financial actions need explicit confirmation** (a dialog plus "confirm refund ORD-…") and only create *pending* requests that staff review.
- **Resource limits:** 2 concurrent LLM calls, 4 concurrent chats, at most 3 routing hops, top-k ≤ 8, 150 s overall timeout, 10 s per tool, 4096-token context.

---

## Tests (all executed; see the final report for counts)

| Suite | Command | What it covers |
|---|---|---|
| Backend unit (mock LLM) | `make test-backend` | auth, API keys (hashing, scopes, expiry, revocation, privilege limits), refresh rotation and reuse detection, CSRF, lockout, RBAC, customer isolation, chat API, SSE streaming, routing, sentiment, validator, RAG ingestion (MD/TXT/CSV/DOCX), hybrid search, keyword fallback, secure tools, prompt injection, tickets, escalation, refunds, analytics, CSV export, settings, rate limiting, persistence across restart |
| Backend integration (real Ollama) | `make test-integration` | model health, 768-dim embeddings, LLM JSON intent fallback, real RAG answer with citation, grounded order answer, injection resistance |
| Frontend unit | `make test-frontend` | SSE parser, formatters, validation, Markdown sanitization (no raw HTML or `javascript:` links), chat message component |
| End-to-end | `make test-e2e` | navigation (desktop + mobile), auth guards, full workflow: register → RAG chat → order lookup → escalate → admin replies and resolves → customer sees reply; admin creates, uses and revokes an API key |

Playwright uses your installed Google Chrome (`channel: chrome`), so no browser download is needed.
To use Playwright's bundled Chromium instead: `npx playwright install chromium` and `PW_CHANNEL= make test-e2e`.

---

## Project layout

```
backend/app/   api/v1 · agents (LangGraph, classifier, validator, Ollama client) · tools · rag ·
               models · schemas · services · database · middleware · core · utils · seed_data
backend/migrations/   Alembic (initial schema + SQLite FTS5 keyword index)
backend/tests/        unit/ (mock LLM) · integration/ (real Ollama)
frontend/src/  pages (public · customer · admin) · components · layouts · services · hooks · stores · types · utils
frontend/e2e/  Playwright specs
scripts/       setup.sh · start.sh · stop.sh · seed.py · create_admin.py
docs/          architecture.md · api.md · database.md
data/          sqlite/ · chromadb/ · uploads/ · logs/   (git-ignored, created at runtime)
```

## Buttons & account features

Every interactive element is listed in **[docs/button-audit.md](docs/button-audit.md)**, generated from the
code by `make audit`: the page, file and line, handler, backend endpoint and whether an end-to-end test
clicks it. The audit added or fixed:

- **Forgot / reset password:** the sign-in page links to *Forgot password?*. This app has no mail server, so the
  one-time link (30 min) is written to `data/logs/outbox.log`, and admins can create one under **Users & Roles → Reset link**.
  Using a link signs the account out everywhere.
- **Chat:** **Stop** cancels the answer on the server, and the ⋯ menu offers **Rename**, **Download** (.md/.txt/.json),
  **Clear messages** and **Delete conversation**. History rows can be renamed and downloaded too.
- **Knowledge base:** **New article** (write Markdown in the browser) and **Edit content** (Markdown/TXT) re-index automatically.
- **Tickets (staff):** **Escalate** / **Remove escalation** (escalating raises the priority and auto-assigns), plus **Reopen**.
- **AI model:** **Test AI connection** runs a real generation and embedding against Ollama and reports the timings.
- **Everywhere:** **Refresh** on list and dashboard pages, **Reset to defaults** per settings section, **notification
  preferences** and show/hide password on the profile page. Support agents now get their own **Profile & preferences**
  page (their account menu used to bounce back to the dashboard).

Deletes are permanent after a confirmation dialog, so there is no "Restore"; tickets can be reopened instead.

## Using the API docs (Swagger)

Open http://localhost:8000/docs. **Protected endpoints return `401` until you sign in**, so first:

1. Click **Authorize** (top right).
2. In **OAuth2PasswordBearer**, enter your e-mail as *username* plus your password, then click **Authorize** and **Close**.
3. Expand any endpoint and click **Execute**. Sign-in is remembered when you reload the page.

Notes: use real IDs from list endpoints (e.g. `GET /orders`) because made-up IDs return `404`. Destructive
endpoints need `confirm=true`, otherwise they return `400`. Customer accounts only see their own data,
and `/admin/...` endpoints need an agent or admin account.

## API keys (for integrations)

You don't need any third-party API key: the AI runs locally through Ollama. For connecting **other
apps to this API** (a website chat widget, a CRM, a script), administrators can create long-lived
keys under **Admin → API Keys**:

- **Format:** `csa_…`, 256 bits of randomness. Only a SHA-256 hash is stored, and the full key is shown once.
- **Identity:** each key acts as an owner account and inherits its role and data scope. Prefer a dedicated support-agent account over an admin.
- **Access:** *read only* (GET) or *read + write*. Optional expiry (30/90/365 days or never), a limit of 10 active keys per account, and last-used time and IP are tracked.
- **Safety:** keys can never create other keys or change passwords, profiles, roles, users or settings; those require an interactive login. Revocation is immediate, and creation, revocation and failed key logins are audited.

```bash
curl http://localhost:8000/api/v1/orders -H "X-API-Key: csa_your_key_here"
```

In Swagger (`/docs`) click **Authorize** and paste the key into the **APIKeyHeader** field.

## Configuration
All settings are environment variables in `backend/.env` (see `backend/.env.example`). Relative
paths such as `DATABASE_URL=sqlite:///./data/sqlite/support.db` are resolved against the project
root, so it doesn't matter where you launch from. Runtime settings (model, temperature, RAG
top-k/threshold/chunking, enabled agents, refund window…) are editable by admins in the UI and
stored in `system_settings`.

## Troubleshooting
- **"Local AI is unavailable" banner:** start Ollama (`ollama serve` or open the Ollama app) and make sure both models are pulled (`ollama list`). Everything else keeps working meanwhile.
- **Port in use:** `make start` never kills other programs. Free the port or run `BACKEND_PORT=8001 FRONTEND_PORT=5174 make start` (and set `VITE_BACKEND_URL` accordingly).
- **Slow first answer:** the first request loads the model into memory (~2 GB); later answers usually take 5–20 s on an M1 with 8 GB of RAM and stream as they generate.
- **Reset all data:** `make clean-data` (asks for confirmation), then `make seed`.

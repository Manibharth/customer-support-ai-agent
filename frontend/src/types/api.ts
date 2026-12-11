export type Role = 'customer' | 'agent' | 'admin'

export interface Customer {
  id: number
  customer_number: string
  phone?: string | null
  company?: string | null
  address_line?: string | null
  city?: string | null
  country?: string | null
  tier: string
  is_demo: boolean
}

export interface User {
  id: number
  email: string
  full_name: string
  role: Role
  is_active: boolean
  is_demo?: boolean
  created_at?: string | null
  last_login_at?: string | null
  customer?: Customer | null
}

export interface TokenResponse {
  access_token: string
  token_type: string
  expires_in: number
  user: User
}

export interface Page<T> {
  items: T[]
  total: number
  page: number
  page_size: number
  pages: number
}

export interface Citation {
  document_id: number
  chunk_id: number
  title: string
  page?: number | null
  section?: string | null
  score: number
  snippet: string
}

export interface ChatAction {
  type: 'request_human' | 'create_ticket' | 'confirm_refund' | 'link'
  label: string
  href?: string
  order_number?: string
  amount?: number
}

export interface Attachment {
  id: number
  filename: string
  content_type: string
  size_bytes: number
}

export interface ChatMessage {
  id: number
  conversation_id: number
  role: 'user' | 'assistant' | 'agent' | 'system'
  content: string
  agent_name?: string | null
  intent?: string | null
  sentiment?: string | null
  latency_ms?: number | null
  citations: Citation[]
  actions: ChatAction[]
  meta: {
    validation?: { passed: boolean; action: string; violations: { type: string; detail?: string }[] }
    trace?: { agent: string; step: string; [k: string]: unknown }[]
    llm_used?: boolean
    degraded?: boolean
    sender_name?: string
    ticket_number?: string
  }
  attachments: Attachment[]
  created_at: string | null
  pending?: boolean
}

export interface Conversation {
  id: number
  title: string
  status: 'active' | 'escalated' | 'resolved' | 'closed'
  summary?: string | null
  message_count: number
  last_intent?: string | null
  last_sentiment?: string | null
  human_requested: boolean
  assigned_agent_id?: number | null
  last_message_at?: string | null
  created_at?: string | null
  is_demo?: boolean
  customer?: { id: number; full_name: string; email: string }
  last_message?: { role: string; content: string } | null
  messages?: ChatMessage[]
  tickets?: { id: number; ticket_number: string; status: string; priority: string }[]
}

export type TicketStatus = 'open' | 'in_progress' | 'pending' | 'resolved' | 'closed'
export type TicketPriority = 'low' | 'medium' | 'high' | 'urgent'

export interface TicketComment {
  id: number
  body: string
  is_internal: boolean
  created_at: string | null
  author?: { id: number; full_name: string; role: Role } | null
}

export interface Ticket {
  id: number
  ticket_number: string
  subject: string
  description: string
  category: string
  priority: TicketPriority
  status: TicketStatus
  source: string
  is_escalated: boolean
  conversation_id?: number | null
  order_id?: number | null
  ai_summary?: string | null
  sentiment?: string | null
  customer?: { id: number; full_name: string; email: string } | null
  assignee?: { id: number; full_name: string } | null
  first_response_at?: string | null
  resolved_at?: string | null
  created_at?: string | null
  updated_at?: string | null
  is_demo?: boolean
  comments?: TicketComment[]
  assignments?: { assigned_to?: string | null; assigned_by?: string | null; note?: string | null; created_at?: string | null }[]
}

export interface Invoice {
  id: number
  invoice_number: string
  order_id: number
  order_number?: string
  amount: number
  currency: string
  status: string
  payment_method?: string | null
  issued_at?: string | null
  due_at?: string | null
  paid_at?: string | null
  failure_reason?: string | null
  is_demo: boolean
}

export interface RefundEligibility {
  order_number: string
  eligible: boolean
  reasons: string[]
  max_refund_amount: number
  currency: string
  refund_window_days: number
  days_since_delivery?: number | null
  requires_senior_review?: boolean
  existing_refund?: string | null
}

export interface Order {
  id: number
  order_number: string
  status: string
  total_amount: number
  currency: string
  placed_at?: string | null
  shipped_at?: string | null
  estimated_delivery?: string | null
  delivered_at?: string | null
  carrier?: string | null
  tracking_number?: string | null
  shipping_address?: string | null
  is_demo: boolean
  items: { product_name: string; sku: string; quantity: number; unit_price: number }[]
  invoice?: Invoice | null
  refund_eligibility?: RefundEligibility
  refunds?: Refund[]
  customer?: { id: number; user_id: number; customer_number: string; full_name: string; email: string } | null
}

export interface Refund {
  id: number
  refund_number: string
  order_id: number
  order_number?: string | null
  amount: number
  reason: string
  status: 'pending' | 'approved' | 'rejected' | 'cancelled'
  source: string
  decision_note?: string | null
  decided_at?: string | null
  created_at?: string | null
  is_demo: boolean
  customer?: { full_name: string; email: string; customer_number: string } | null
}

export interface KnowledgeDoc {
  id: number
  title: string
  filename: string
  file_type: string
  size_bytes: number
  category: string
  status: 'pending' | 'processing' | 'indexed' | 'partial' | 'failed'
  error?: string | null
  chunk_count: number
  page_count?: number | null
  is_published: boolean
  last_indexed_at?: string | null
  created_at?: string | null
  chunks?: { index: number; page?: number | null; section?: string | null; content: string; token_count: number; embedded: boolean }[]
}

export interface Notification {
  id: number
  type: string
  title: string
  body?: string | null
  link?: string | null
  is_read: boolean
  created_at: string | null
}

export interface SettingItem {
  key: string
  value: unknown
  default: unknown
  category: string
  description: string
  constraints: { min?: number; max?: number; choices?: string[]; max_len?: number }
}

export interface DashboardData {
  range: { start: string; end: string }
  totals: {
    total_customers: number
    new_customers: number
    total_conversations: number
    open_tickets: number
    pending_tickets: number
    resolved_tickets: number
    resolved_in_range: number
    tickets_in_range: number
    ai_resolution_rate: number
    human_escalation_rate: number
    avg_response_time_ms: number | null
    avg_first_human_response_hours: number | null
    csat_score: number | null
    feedback_count: number
    avg_rating: number | null
    pending_refunds: number
  }
  daily_volume: { date: string; conversations: number; messages: number; tickets: number; escalations: number }[]
  ticket_priority: { priority: string; count: number }[]
  ticket_status: { status: string; count: number }[]
  ticket_category: { category: string; count: number }[]
}

export interface AgentPerf {
  agent: string
  steps: number
  responses: number
  avg_latency_ms: number | null
  errors: number
  denied: number
  flagged: number
  success_rate: number
  positive_feedback_rate: number | null
  feedback_count: number
}

export interface AnalyticsData extends DashboardData {
  agent_performance: AgentPerf[]
  knowledge: {
    searches: number
    searches_with_results: number
    hit_rate: number
    avg_top_score: number | null
    avg_latency_ms: number | null
    top_documents: { title: string; citations: number }[]
    documents_by_status: Record<string, number>
  }
  intents: { intent: string; count: number }[]
  sentiment: { sentiment: string; count: number }[]
}

export interface ReadyStatus {
  status: 'ready' | 'degraded' | 'unavailable'
  ai_available: boolean
  checks: Record<string, { ok: boolean; [k: string]: unknown }>
}

export interface ApiKeyItem {
  id: number
  name: string
  key_preview: string
  scopes: string[]
  status: 'active' | 'expired' | 'revoked'
  owner?: { id: number; full_name: string; email: string; role: Role } | null
  created_by?: string | null
  created_at?: string | null
  expires_at?: string | null
  last_used_at?: string | null
  last_used_ip?: string | null
  revoked_at?: string | null
}

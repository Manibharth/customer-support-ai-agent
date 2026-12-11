export function cn(...parts: (string | false | null | undefined)[]): string {
  return parts.filter(Boolean).join(' ')
}

// The API returns naive UTC timestamps; make them explicit so the browser converts to local time.
export function toDate(value?: string | null): Date | null {
  if (!value) return null
  const v = /[zZ]|[+-]\d\d:?\d\d$/.test(value) ? value : `${value}Z`
  const d = new Date(v)
  return Number.isNaN(d.getTime()) ? null : d
}

export function formatDate(value?: string | null, withTime = false): string {
  const d = toDate(value)
  if (!d) return '—'
  return d.toLocaleString(undefined, withTime
    ? { month: 'short', day: 'numeric', year: 'numeric', hour: '2-digit', minute: '2-digit' }
    : { month: 'short', day: 'numeric', year: 'numeric' })
}

export function timeAgo(value?: string | null): string {
  const d = toDate(value)
  if (!d) return '—'
  const s = Math.round((Date.now() - d.getTime()) / 1000)
  if (s < 45) return 'just now'
  const m = Math.round(s / 60)
  if (m < 60) return `${m}m ago`
  const h = Math.round(m / 60)
  if (h < 24) return `${h}h ago`
  const days = Math.round(h / 24)
  if (days < 30) return `${days}d ago`
  return formatDate(value)
}

export function money(amount?: number | null, currency = 'USD'): string {
  if (amount === undefined || amount === null) return '—'
  return new Intl.NumberFormat(undefined, { style: 'currency', currency }).format(amount)
}

export function bytes(n: number): string {
  if (n < 1024) return `${n} B`
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`
  return `${(n / 1024 / 1024).toFixed(1)} MB`
}

export function titleCase(s?: string | null): string {
  if (!s) return '—'
  return s.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())
}

export function ms(n?: number | null): string {
  if (n === undefined || n === null) return '—'
  return n >= 1000 ? `${(n / 1000).toFixed(1)}s` : `${n}ms`
}

export function initials(name?: string | null): string {
  if (!name) return '?'
  return name
    .replace(/\(.*?\)/g, '')
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase() ?? '')
    .join('')
}

export const AGENT_LABELS: Record<string, string> = {
  faq: 'FAQ agent',
  order: 'Order agent',
  billing: 'Billing agent',
  refund: 'Refund agent',
  technical: 'Tech support agent',
  ticket: 'Ticket agent',
  escalation: 'Escalation agent',
  general: 'Assistant',
  supervisor: 'Supervisor',
  validation: 'Validation agent',
  sentiment: 'Sentiment agent',
  human: 'Support agent',
  system: 'System',
}

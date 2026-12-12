import { Link, useNavigate } from 'react-router'
import { useQuery } from '@tanstack/react-query'
import { ArrowRight, BookOpen, MessageSquare, Package, RotateCcw, Sparkles, Ticket } from 'lucide-react'
import { PageHeader, StatCard } from '../../components/ui/data'
import { Card, CardHeader, DemoBadge, Skeleton, StatusBadge } from '../../components/ui/primitives'
import { EmptyState } from '../../components/ui/overlay'
import { api } from '../../services/api'
import { useAuthStore } from '../../stores/auth'
import type { Conversation, Order, Page, Ticket as TicketT } from '../../types/api'
import { formatDate, money, timeAgo } from '../../utils/format'
import { SUGGESTIONS } from './Chat'

export default function CustomerDashboard() {
  const user = useAuthStore((s) => s.user)
  const navigate = useNavigate()
  const orders = useQuery({ queryKey: ['orders', 'recent'], queryFn: () => api<Page<Order>>('/orders', { query: { page_size: 5 } }) })
  const tickets = useQuery({ queryKey: ['tickets', 'recent'], queryFn: () => api<Page<TicketT>>('/tickets', { query: { page_size: 5 } }) })
  const convs = useQuery({ queryKey: ['conversations', 'recent'], queryFn: () => api<Page<Conversation>>('/conversations', { query: { page_size: 5 } }) })
  const openTickets = tickets.data?.items.filter((t) => !['resolved', 'closed'].includes(t.status)).length ?? 0
  const inTransit = orders.data?.items.filter((o) => ['processing', 'shipped'].includes(o.status)).length ?? 0

  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader refreshable eyebrow="Dashboard" title={`Welcome back, ${user?.full_name.split(' ')[0] ?? ''}`} description="Your orders, tickets and conversations at a glance." />

      <Card className="mb-6 overflow-hidden">
        <div className="relative flex flex-col gap-4 overflow-hidden bg-navy-900 p-6 text-navy-50 md:flex-row md:items-center md:justify-between">
          <div aria-hidden className="pointer-events-none absolute -right-16 -top-24 h-72 w-72 rounded-full blur-2xl" style={{ background: 'radial-gradient(closest-side, color-mix(in oklab, var(--color-indigo-600) 32%, transparent), transparent)' }} />
          <div className="flex items-start gap-4">
            <span className="rounded-xl bg-navy-800 p-3 text-indigo-300"><Sparkles className="h-6 w-6" /></span>
            <div>
              <h2 className="text-lg font-semibold">Ask the AI assistant</h2>
              <p className="text-sm text-navy-200">Instant answers from your account data and our help center, 24/7.</p>
            </div>
          </div>
          <Link to="/app/chat" className="relative inline-flex h-10 items-center gap-2 self-start rounded-lg bg-indigo-600 px-4 text-sm font-medium text-on-accent hover:bg-indigo-500 md:self-auto">Start a chat <ArrowRight className="h-4 w-4" /></Link>
        </div>
        <div className="flex flex-wrap gap-2 p-4">
          {SUGGESTIONS.map((s) => (
            <button key={s} onClick={() => navigate('/app/chat', { state: { prefill: s } })} className="rounded-full bg-slate-100 px-3 py-1.5 text-xs text-slate-700 hover:bg-indigo-50 hover:text-indigo-700 dark:bg-navy-800 dark:text-slate-300">{s}</button>
          ))}
        </div>
      </Card>

      <div className="mb-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard label="Orders" value={orders.data?.total ?? '—'} hint={`${inTransit} in progress`} icon={<Package className="h-5 w-5" />} />
        <StatCard label="Open tickets" value={tickets.data ? openTickets : '—'} hint={`${tickets.data?.total ?? 0} total`} icon={<Ticket className="h-5 w-5" />} tone="amber" />
        <StatCard label="Conversations" value={convs.data?.total ?? '—'} icon={<MessageSquare className="h-5 w-5" />} tone="navy" />
        <StatCard label="Help articles" value={<Link to="/app/help" className="text-base text-indigo-700 hover:underline dark:text-indigo-300">Browse →</Link>} icon={<BookOpen className="h-5 w-5" />} tone="green" />
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader title="Recent orders" action={<Link to="/app/orders" className="text-xs font-medium text-indigo-700 hover:underline dark:text-indigo-300">View all</Link>} />
          {orders.isLoading ? <div className="space-y-2 p-5">{[1, 2, 3].map((i) => <Skeleton key={i} className="h-10" />)}</div> : orders.data?.items.length ? (
            <ul className="divide-y divide-slate-100 dark:divide-navy-800">
              {orders.data.items.map((o) => (
                <li key={o.id}>
                  <Link to={`/app/orders/${o.id}`} className="flex items-center justify-between gap-3 px-5 py-3 hover:bg-slate-50 dark:hover:bg-navy-800/50">
                    <div className="min-w-0">
                      <p className="flex items-center gap-2 text-sm font-medium">{o.order_number} {o.is_demo && <DemoBadge />}</p>
                      <p className="truncate text-xs text-slate-500">{o.items.map((i) => i.product_name).join(', ')}</p>
                    </div>
                    <div className="text-right">
                      <StatusBadge value={o.status} />
                      <p className="mt-1 text-xs text-slate-500">{money(o.total_amount, o.currency)}</p>
                    </div>
                  </Link>
                </li>
              ))}
            </ul>
          ) : <EmptyState icon={<Package className="h-6 w-6" />} title="No orders yet" />}
        </Card>

        <Card>
          <CardHeader title="Recent tickets" action={<Link to="/app/tickets" className="text-xs font-medium text-indigo-700 hover:underline dark:text-indigo-300">View all</Link>} />
          {tickets.isLoading ? <div className="space-y-2 p-5">{[1, 2, 3].map((i) => <Skeleton key={i} className="h-10" />)}</div> : tickets.data?.items.length ? (
            <ul className="divide-y divide-slate-100 dark:divide-navy-800">
              {tickets.data.items.map((t) => (
                <li key={t.id}>
                  <Link to={`/app/tickets/${t.id}`} className="flex items-center justify-between gap-3 px-5 py-3 hover:bg-slate-50 dark:hover:bg-navy-800/50">
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium">{t.subject}</p>
                      <p className="text-xs text-slate-500">{t.ticket_number} · {formatDate(t.created_at)}</p>
                    </div>
                    <StatusBadge value={t.status} />
                  </Link>
                </li>
              ))}
            </ul>
          ) : <EmptyState icon={<Ticket className="h-6 w-6" />} title="No tickets" description="The assistant creates one automatically if it can't solve your issue." />}
        </Card>

        <Card className="lg:col-span-2">
          <CardHeader title="Recent conversations" action={<Link to="/app/conversations" className="text-xs font-medium text-indigo-700 hover:underline dark:text-indigo-300">History</Link>} />
          {convs.data?.items.length ? (
            <ul className="grid divide-y divide-slate-100 md:grid-cols-2 md:divide-y-0 dark:divide-navy-800">
              {convs.data.items.map((c) => (
                <li key={c.id}>
                  <Link to={`/app/chat/${c.id}`} className="flex items-center gap-3 px-5 py-3 hover:bg-slate-50 dark:hover:bg-navy-800/50">
                    <MessageSquare className="h-4 w-4 shrink-0 text-slate-400" />
                    <span className="min-w-0 flex-1 truncate text-sm">{c.title}</span>
                    <span className="text-xs text-slate-400">{timeAgo(c.last_message_at)}</span>
                  </Link>
                </li>
              ))}
            </ul>
          ) : <EmptyState icon={<MessageSquare className="h-6 w-6" />} title="No conversations yet" action={<Link to="/app/chat" className="text-sm font-medium text-indigo-700">Start chatting →</Link>} />}
        </Card>
      </div>
      <p className="mt-6 flex items-center gap-1.5 text-xs text-slate-500"><RotateCcw className="h-3.5 w-3.5" /> Orders and payments in this environment are demonstration data — no real transactions take place.</p>
    </div>
  )
}

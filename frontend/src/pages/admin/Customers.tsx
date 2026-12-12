import { useState } from 'react'
import { Link, useParams } from 'react-router'
import { useQuery } from '@tanstack/react-query'
import { ArrowLeft, Users } from 'lucide-react'
import { KeyValue, PageHeader, Pagination, SearchInput, Table, Td, Toolbar } from '../../components/ui/data'
import { EmptyState, ErrorState } from '../../components/ui/overlay'
import { Avatar, Badge, Card, CardHeader, DemoBadge, Skeleton, SkeletonRows, StatusBadge } from '../../components/ui/primitives'
import { useDebounce } from '../../hooks/useDebounce'
import { api, errorMessage } from '../../services/api'
import type { Conversation, Order, Page, Ticket, User } from '../../types/api'
import { formatDate, money, timeAgo } from '../../utils/format'

interface CustomerRow {
  user_id: number; customer_id: number; customer_number: string; full_name: string; email: string; tier: string; city?: string; country?: string
  is_active: boolean; is_demo: boolean; created_at: string; last_login_at?: string; conversations: number; tickets: number; orders: number
}

export function Customers() {
  const [q, setQ] = useState('')
  const [page, setPage] = useState(1)
  const dq = useDebounce(q)
  const list = useQuery({ queryKey: ['customers', dq, page], queryFn: () => api<Page<CustomerRow>>('/admin/customers', { query: { q: dq, page, page_size: 20 } }) })
  return (
    <div className="mx-auto max-w-7xl">
      <PageHeader refreshable title="Customers" description="Every customer account with support activity." />
      <Card>
        <Toolbar><SearchInput value={q} onChange={(v) => { setQ(v); setPage(1) }} placeholder="Search name, email or customer number" className="sm:w-96" /></Toolbar>
        {list.isLoading ? <SkeletonRows /> : list.isError ? <ErrorState message={errorMessage(list.error)} onRetry={() => list.refetch()} /> : list.data?.items.length ? (
          <>
            <Table head={['Customer', 'Number', 'Location', 'Tier', 'Orders', 'Tickets', 'Chats', 'Last login']}>
              {list.data.items.map((c) => (
                <tr key={c.user_id} className="hover:bg-slate-50 dark:hover:bg-navy-800/40">
                  <Td>
                    <Link to={`/admin/customers/${c.user_id}`} className="flex items-center gap-3">
                      <Avatar name={c.full_name} />
                      <span><span className="block font-medium text-slate-900 hover:text-indigo-700 dark:text-slate-50">{c.full_name}</span><span className="text-xs text-slate-500">{c.email}</span></span>
                    </Link>
                  </Td>
                  <Td className="font-mono text-xs">{c.customer_number} {c.is_demo && <DemoBadge />}</Td>
                  <Td>{[c.city, c.country].filter(Boolean).join(', ') || '—'}</Td>
                  <Td><Badge tone={c.tier === 'premium' ? 'violet' : 'slate'}>{c.tier}</Badge></Td>
                  <Td>{c.orders}</Td><Td>{c.tickets}</Td><Td>{c.conversations}</Td>
                  <Td>{timeAgo(c.last_login_at)}</Td>
                </tr>
              ))}
            </Table>
            <Pagination page={list.data.page} pages={list.data.pages} total={list.data.total} onPage={setPage} />
          </>
        ) : <EmptyState icon={<Users className="h-6 w-6" />} title="No customers found" />}
      </Card>
    </div>
  )
}

export function CustomerDetail() {
  const { id } = useParams()
  const d = useQuery({ queryKey: ['customer', id], queryFn: () => api<{ user: User; tickets: Ticket[]; conversations: Conversation[]; orders: Order[] }>(`/admin/customers/${id}`) })
  if (d.isLoading) return <div className="mx-auto max-w-6xl space-y-3"><Skeleton className="h-10 w-1/3" /><Skeleton className="h-40" /></div>
  if (d.isError || !d.data) return <Card className="mx-auto max-w-6xl"><ErrorState message={errorMessage(d.error)} onRetry={() => d.refetch()} /></Card>
  const { user, tickets, conversations, orders } = d.data
  const c = user.customer
  return (
    <div className="mx-auto max-w-6xl">
      <Link to="/admin/customers" className="mb-4 inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-800 dark:hover:text-slate-50"><ArrowLeft className="h-4 w-4" /> Customers</Link>
      <div className="mb-6 flex items-center gap-4">
        <Avatar name={user.full_name} className="h-14 w-14 text-lg" />
        <div><h1 className="text-2xl font-semibold">{user.full_name}</h1><p className="text-sm text-slate-500">{user.email}</p></div>
        {c?.is_demo && <DemoBadge />}
      </div>
      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="p-5">
          <KeyValue items={[
            ['Customer number', c?.customer_number], ['Tier', c?.tier], ['Phone', c?.phone ?? '—'], ['Company', c?.company ?? '—'],
            ['Location', [c?.city, c?.country].filter(Boolean).join(', ') || '—'], ['Status', user.is_active ? 'Active' : 'Disabled'],
            ['Joined', formatDate(user.created_at)], ['Last login', formatDate(user.last_login_at, true)],
          ]} />
        </Card>
        <Card className="lg:col-span-2">
          <CardHeader title="Orders" />
          <Table head={['Order', 'Status', 'Total', 'Payment', 'Placed']}>
            {orders.map((o) => (
              <tr key={o.id}><Td className="font-medium">{o.order_number}</Td><Td><StatusBadge value={o.status} /></Td><Td>{money(o.total_amount)}</Td><Td><StatusBadge value={o.invoice?.status} /></Td><Td>{formatDate(o.placed_at)}</Td></tr>
            ))}
          </Table>
        </Card>
        <Card className="lg:col-span-2">
          <CardHeader title="Tickets" />
          {tickets.length ? (
            <ul className="divide-y divide-slate-100 dark:divide-navy-800">
              {tickets.map((t) => <li key={t.id}><Link to={`/admin/tickets/${t.id}`} className="flex items-center justify-between gap-2 px-5 py-3 text-sm hover:bg-slate-50 dark:hover:bg-navy-800/50"><span className="truncate">{t.subject}</span><span className="flex gap-1"><StatusBadge value={t.priority} /><StatusBadge value={t.status} /></span></Link></li>)}
            </ul>
          ) : <EmptyState title="No tickets" />}
        </Card>
        <Card>
          <CardHeader title="Conversations" />
          {conversations.length ? (
            <ul className="divide-y divide-slate-100 dark:divide-navy-800">
              {conversations.map((cv) => <li key={cv.id}><Link to={`/admin/conversations/${cv.id}`} className="block px-5 py-3 text-sm hover:bg-slate-50 dark:hover:bg-navy-800/50"><p className="truncate">{cv.title}</p><p className="text-xs text-slate-500">{timeAgo(cv.last_message_at)} · {cv.status}</p></Link></li>)}
            </ul>
          ) : <EmptyState title="No conversations" />}
        </Card>
      </div>
    </div>
  )
}

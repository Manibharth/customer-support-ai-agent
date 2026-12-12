import { useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, Headset, Inbox as InboxIcon, MessageSquare, Send, Ticket as TicketIcon, UserRound } from 'lucide-react'
import { ChatMessageItem } from '../../components/chat/ChatMessage'
import { PageHeader, Pagination, SearchInput, Table, Td, Toolbar } from '../../components/ui/data'
import { EmptyState, ErrorState } from '../../components/ui/overlay'
import { Badge, Button, Card, CardHeader, DemoBadge, Select, Skeleton, SkeletonRows, StatusBadge, Textarea } from '../../components/ui/primitives'
import { useDebounce } from '../../hooks/useDebounce'
import { api, errorMessage } from '../../services/api'
import { toast } from '../../stores/ui'
import type { Conversation, Page, Ticket } from '../../types/api'
import { formatDate, timeAgo, titleCase } from '../../utils/format'

function TicketRow({ t }: { t: Ticket }) {
  return (
    <li>
      <Link to={`/admin/tickets/${t.id}`} className="block px-5 py-3 hover:bg-slate-50 dark:hover:bg-navy-800/50">
        <div className="flex items-center justify-between gap-2">
          <p className="truncate text-sm font-medium">{t.subject}</p>
          <StatusBadge value={t.priority} />
        </div>
        <p className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-500">
          <span className="font-mono">{t.ticket_number}</span> · {t.customer?.full_name} · {timeAgo(t.created_at)}
          <StatusBadge value={t.status} />
          {t.is_escalated && <Badge tone="red">Escalated</Badge>}
        </p>
      </Link>
    </li>
  )
}

export function Inbox() {
  const q = useQuery({
    queryKey: ['inbox'],
    queryFn: () => api<{ assigned_to_me: Ticket[]; unassigned: Ticket[]; escalated: Ticket[]; waiting_conversations: Conversation[] }>('/admin/inbox'),
    refetchInterval: 15000,
  })
  const section = (title: string, desc: string, items: Ticket[] | undefined, empty: string) => (
    <Card>
      <CardHeader title={<span className="flex items-center gap-2">{title} <Badge>{items?.length ?? 0}</Badge></span>} description={desc} />
      {q.isLoading ? <SkeletonRows rows={3} /> : items?.length ? <ul className="max-h-[28rem] divide-y divide-slate-100 overflow-y-auto dark:divide-navy-800">{items.map((t) => <TicketRow key={t.id} t={t} />)}</ul> : <EmptyState title={empty} />}
    </Card>
  )
  return (
    <div className="mx-auto max-w-7xl">
      <PageHeader refreshable eyebrow="Human support" title="Support inbox" description="Escalations from the AI assistant and tickets that need a person. Refreshes automatically." />
      {q.isError && <Card className="mb-6"><ErrorState message={errorMessage(q.error)} onRetry={() => q.refetch()} /></Card>}
      <Card className="mb-6">
        <CardHeader title={<span className="flex items-center gap-2"><Headset className="h-4 w-4 text-rose-500" /> Customers waiting in chat <Badge tone="red">{q.data?.waiting_conversations.length ?? 0}</Badge></span>} description="Conversations handed over by the escalation agent — reply directly in the chat." />
        {q.data?.waiting_conversations.length ? (
          <ul className="grid divide-y divide-slate-100 md:grid-cols-2 md:divide-y-0 dark:divide-navy-800">
            {q.data.waiting_conversations.map((c) => (
              <li key={c.id}>
                <Link to={`/admin/conversations/${c.id}`} className="flex items-center gap-3 px-5 py-3 hover:bg-slate-50 dark:hover:bg-navy-800/50">
                  <UserRound className="h-8 w-8 rounded-full bg-rose-50 p-1.5 text-rose-500 dark:bg-rose-500/10" />
                  <div className="min-w-0 flex-1"><p className="truncate text-sm font-medium">{c.customer?.full_name}</p><p className="truncate text-xs text-slate-500">{c.title}</p></div>
                  <span className="text-xs text-slate-400">{timeAgo(c.last_message_at)}</span>
                </Link>
              </li>
            ))}
          </ul>
        ) : <EmptyState icon={<InboxIcon className="h-6 w-6" />} title="No one is waiting" description="Escalated chats will appear here." />}
      </Card>
      <div className="grid gap-6 xl:grid-cols-3">
        {section('Assigned to me', 'Open tickets you own', q.data?.assigned_to_me, 'Nothing assigned to you')}
        {section('Escalated', 'Customers who asked for a human', q.data?.escalated, 'No open escalations')}
        {section('Unassigned', 'Pick one up', q.data?.unassigned, 'Every ticket has an owner')}
      </div>
    </div>
  )
}

export function LiveConversations() {
  const [q, setQ] = useState('')
  const [status, setStatus] = useState('')
  const [page, setPage] = useState(1)
  const dq = useDebounce(q)
  const list = useQuery({
    queryKey: ['admin-conversations', { dq, status, page }],
    queryFn: () => api<Page<Conversation>>('/admin/conversations', { query: { q: dq, status, page, page_size: 20 } }),
    refetchInterval: 10000,
  })
  return (
    <div className="mx-auto max-w-7xl">
      <PageHeader refreshable title="Live conversations" description="Monitor AI conversations in real time and step in when needed." />
      <Card>
        <Toolbar>
          <SearchInput value={q} onChange={(v) => { setQ(v); setPage(1) }} placeholder="Search customer or title" className="sm:w-72" />
          <Select value={status} onChange={(e) => { setStatus(e.target.value); setPage(1) }} className="sm:w-44" aria-label="Status">
            <option value="">All statuses</option>
            {['active', 'escalated', 'resolved'].map((s) => <option key={s} value={s}>{titleCase(s)}</option>)}
          </Select>
          <span className="flex items-center gap-1.5 text-xs text-slate-500 sm:ml-auto"><span className="h-2 w-2 animate-pulse rounded-full bg-emerald-500" /> Live · refreshes every 10s</span>
        </Toolbar>
        {list.isLoading ? <SkeletonRows /> : list.isError ? <ErrorState message={errorMessage(list.error)} onRetry={() => list.refetch()} /> : list.data?.items.length ? (
          <>
            <Table head={['Customer', 'Conversation', 'Last message', 'Intent', 'Sentiment', 'Status', 'Activity']}>
              {list.data.items.map((c) => (
                <tr key={c.id} className="hover:bg-slate-50 dark:hover:bg-navy-800/40">
                  <Td><p className="font-medium text-slate-900 dark:text-slate-50">{c.customer?.full_name}</p><p className="text-xs text-slate-500">{c.customer?.email}</p></Td>
                  <Td><Link to={`/admin/conversations/${c.id}`} className="font-medium text-indigo-700 hover:underline dark:text-indigo-300">{c.title}</Link>{c.is_demo && <span className="ml-2"><DemoBadge /></span>}</Td>
                  <Td className="max-w-xs"><p className="truncate text-xs"><span className="font-medium">{c.last_message?.role}:</span> {c.last_message?.content}</p></Td>
                  <Td>{c.last_intent ? <Badge tone="indigo">{c.last_intent}</Badge> : '—'}</Td>
                  <Td><StatusBadge value={c.last_sentiment} /></Td>
                  <Td><StatusBadge value={c.status} /></Td>
                  <Td>{timeAgo(c.last_message_at)}</Td>
                </tr>
              ))}
            </Table>
            <Pagination page={list.data.page} pages={list.data.pages} total={list.data.total} onPage={setPage} />
          </>
        ) : <EmptyState icon={<MessageSquare className="h-6 w-6" />} title="No conversations" />}
      </Card>
    </div>
  )
}

export function ConversationDetail() {
  const { id } = useParams()
  const qc = useQueryClient()
  const [reply, setReply] = useState('')
  const c = useQuery({ queryKey: ['conversation', Number(id)], queryFn: () => api<Conversation>(`/conversations/${id}`), refetchInterval: 8000 })
  const send = useMutation({
    mutationFn: (close: boolean) => api(`/conversations/${id}/agent-reply`, { method: 'POST', body: { content: reply, close } }),
    onSuccess: () => { setReply(''); toast.success('Reply sent to customer'); qc.invalidateQueries({ queryKey: ['conversation', Number(id)] }); qc.invalidateQueries({ queryKey: ['inbox'] }) },
    onError: (e) => toast.error('Reply failed', errorMessage(e)),
  })
  if (c.isLoading) return <div className="mx-auto max-w-6xl space-y-3"><Skeleton className="h-8 w-1/3" /><Skeleton className="h-64" /></div>
  if (c.isError || !c.data) return <Card className="mx-auto max-w-6xl"><ErrorState message={errorMessage(c.error)} onRetry={() => c.refetch()} /></Card>
  const d = c.data
  return (
    <div className="mx-auto max-w-6xl">
      <Link to="/admin/conversations" className="mb-4 inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-800 dark:hover:text-slate-50"><ArrowLeft className="h-4 w-4" /> Conversations</Link>
      <PageHeader title={d.title} description={<span className="flex flex-wrap items-center gap-2">{d.customer?.full_name} · {d.customer?.email} <StatusBadge value={d.status} /></span>} />
      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="flex flex-col lg:col-span-2">
          <div className="max-h-[60vh] flex-1 space-y-5 overflow-y-auto bg-slate-50 p-5 dark:bg-navy-950">
            {d.messages?.map((m) => <ChatMessageItem key={m.id} msg={m} showMeta />)}
          </div>
          <form className="space-y-3 border-t border-slate-100 p-4 dark:border-navy-800" onSubmit={(e) => { e.preventDefault(); if (reply.trim()) send.mutate(false) }}>
            <Textarea rows={3} value={reply} onChange={(e) => setReply(e.target.value)} placeholder="Reply to the customer as a human agent…" aria-label="Agent reply" maxLength={4000} />
            <div className="flex flex-wrap justify-end gap-2">
              <Button variant="secondary" disabled={!reply.trim()} loading={send.isPending} onClick={() => send.mutate(true)}>Send & mark resolved</Button>
              <Button type="submit" disabled={!reply.trim()} loading={send.isPending} icon={<Send className="h-4 w-4" />}>Send reply</Button>
            </div>
          </form>
        </Card>
        <div className="space-y-6">
          <Card className="p-5">
            <h3 className="text-sm font-semibold">Context</h3>
            <dl className="mt-3 space-y-2 text-sm">
              <div className="flex justify-between"><dt className="text-slate-500">Messages</dt><dd>{d.message_count}</dd></div>
              <div className="flex justify-between"><dt className="text-slate-500">Last intent</dt><dd>{d.last_intent ?? '—'}</dd></div>
              <div className="flex justify-between"><dt className="text-slate-500">Sentiment</dt><dd><StatusBadge value={d.last_sentiment} /></dd></div>
              <div className="flex justify-between"><dt className="text-slate-500">Human requested</dt><dd>{d.human_requested ? 'Yes' : 'No'}</dd></div>
              <div className="flex justify-between"><dt className="text-slate-500">Started</dt><dd>{formatDate(d.created_at, true)}</dd></div>
            </dl>
            {d.summary && <p className="mt-4 rounded-lg bg-indigo-50 p-3 text-xs text-indigo-900 dark:bg-indigo-500/10 dark:text-indigo-200"><b>Summary:</b> {d.summary}</p>}
            {d.customer && <Link to={`/admin/customers/${d.customer.id}`} className="mt-4 inline-block text-sm font-medium text-indigo-700 hover:underline dark:text-indigo-300">View customer profile →</Link>}
          </Card>
          <Card>
            <CardHeader title="Linked tickets" />
            {d.tickets?.length ? (
              <ul className="divide-y divide-slate-100 dark:divide-navy-800">
                {d.tickets.map((t) => (
                  <li key={t.id}><Link to={`/admin/tickets/${t.id}`} className="flex items-center justify-between px-5 py-3 text-sm hover:bg-slate-50 dark:hover:bg-navy-800/50"><span className="font-mono">{t.ticket_number}</span><span className="flex gap-1"><StatusBadge value={t.priority} /><StatusBadge value={t.status} /></span></Link></li>
                ))}
              </ul>
            ) : <EmptyState icon={<TicketIcon className="h-5 w-5" />} title="No tickets" />}
          </Card>
        </div>
      </div>
    </div>
  )
}

export function AdminTickets() {
  const [params, setParams] = useSearchParams()
  const [q, setQ] = useState(params.get('q') ?? '')
  const dq = useDebounce(q)
  const status = params.get('status') ?? ''
  const priority = params.get('priority') ?? ''
  const category = params.get('category') ?? ''
  const assigned = params.get('assigned_to') ?? ''
  const sort = params.get('sort') ?? '-created_at'
  const page = Number(params.get('page') ?? 1)
  const setParam = (k: string, v: string) => {
    const next = new URLSearchParams(params)
    if (v) next.set(k, v)
    else next.delete(k)
    if (k !== 'page') next.delete('page')
    setParams(next, { replace: true })
  }
  const list = useQuery({
    queryKey: ['tickets', 'admin', { dq, status, priority, category, assigned, sort, page }],
    queryFn: () => api<Page<Ticket>>('/tickets', { query: { q: dq, status, priority, category, assigned_to: assigned, sort, page, page_size: 20 } }),
  })
  return (
    <div className="mx-auto max-w-7xl">
      <PageHeader refreshable title="Ticket management" description="Filter, sort, assign and resolve support tickets." />
      <Card>
        <Toolbar>
          <SearchInput value={q} onChange={setQ} placeholder="Search number, subject, text" className="sm:w-64" />
          <Select value={status} onChange={(e) => setParam('status', e.target.value)} className="sm:w-36" aria-label="Status">
            <option value="">Any status</option>{['open', 'in_progress', 'pending', 'resolved', 'closed'].map((s) => <option key={s} value={s}>{titleCase(s)}</option>)}
          </Select>
          <Select value={priority} onChange={(e) => setParam('priority', e.target.value)} className="sm:w-36" aria-label="Priority">
            <option value="">Any priority</option>{['urgent', 'high', 'medium', 'low'].map((s) => <option key={s} value={s}>{titleCase(s)}</option>)}
          </Select>
          <Select value={category} onChange={(e) => setParam('category', e.target.value)} className="sm:w-36" aria-label="Category">
            <option value="">Any category</option>{['general', 'order', 'billing', 'refund', 'technical', 'account'].map((s) => <option key={s} value={s}>{titleCase(s)}</option>)}
          </Select>
          <Select value={assigned} onChange={(e) => setParam('assigned_to', e.target.value)} className="sm:w-40" aria-label="Assignee">
            <option value="">Anyone</option><option value="me">Assigned to me</option><option value="unassigned">Unassigned</option>
          </Select>
          <Select value={sort} onChange={(e) => setParam('sort', e.target.value)} className="sm:w-40" aria-label="Sort">
            <option value="-created_at">Newest first</option><option value="created_at">Oldest first</option><option value="priority">Priority</option><option value="-updated_at">Recently updated</option>
          </Select>
        </Toolbar>
        {list.isLoading ? <SkeletonRows /> : list.isError ? <ErrorState message={errorMessage(list.error)} onRetry={() => list.refetch()} /> : list.data?.items.length ? (
          <>
            <Table head={['Ticket', 'Customer', 'Category', 'Priority', 'Status', 'Assignee', 'Created']}>
              {list.data.items.map((t) => (
                <tr key={t.id} className="hover:bg-slate-50 dark:hover:bg-navy-800/40">
                  <Td><Link to={`/admin/tickets/${t.id}`} className="font-medium text-slate-900 hover:text-indigo-700 dark:text-slate-50">{t.subject}</Link><p className="flex items-center gap-2 font-mono text-xs text-slate-500">{t.ticket_number}{t.is_escalated && <Badge tone="red">Escalated</Badge>}</p></Td>
                  <Td>{t.customer?.full_name}</Td>
                  <Td>{titleCase(t.category)}</Td>
                  <Td><StatusBadge value={t.priority} /></Td>
                  <Td><StatusBadge value={t.status} /></Td>
                  <Td>{t.assignee?.full_name ?? <span className="text-slate-400">Unassigned</span>}</Td>
                  <Td>{formatDate(t.created_at)}</Td>
                </tr>
              ))}
            </Table>
            <Pagination page={list.data.page} pages={list.data.pages} total={list.data.total} onPage={(p) => setParam('page', String(p))} />
          </>
        ) : <EmptyState icon={<TicketIcon className="h-6 w-6" />} title="No tickets match these filters" />}
      </Card>
    </div>
  )
}

import { useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { useQuery } from '@tanstack/react-query'
import { ArrowLeft, Plus, Ticket as TicketIcon } from 'lucide-react'
import { PageHeader, Pagination, SearchInput, Table, Td, Toolbar } from '../../components/ui/data'
import { EmptyState, ErrorState } from '../../components/ui/overlay'
import { Button, Card, Field, Input, Select, SkeletonRows, StatusBadge, Textarea, ButtonLink } from '../../components/ui/primitives'
import { TicketView } from '../../components/TicketView'
import { useDebounce } from '../../hooks/useDebounce'
import { api, errorMessage } from '../../services/api'
import { toast } from '../../stores/ui'
import type { Order, Page, Ticket } from '../../types/api'
import { formatDate, titleCase } from '../../utils/format'

export default function Tickets() {
  const [q, setQ] = useState('')
  const [status, setStatus] = useState('')
  const [page, setPage] = useState(1)
  const dq = useDebounce(q)
  const list = useQuery({
    queryKey: ['tickets', 'mine', { dq, status, page }],
    queryFn: () => api<Page<Ticket>>('/tickets', { query: { q: dq, status, page, page_size: 15 } }),
  })
  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader refreshable title="My tickets" description="Track support requests and reply to our team." actions={<ButtonLink to="/app/tickets/new" icon={<Plus className="h-4 w-4" />}>New ticket</ButtonLink>} />
      <Card>
        <Toolbar>
          <SearchInput value={q} onChange={(v) => { setQ(v); setPage(1) }} placeholder="Search tickets" className="sm:w-72" />
          <Select value={status} onChange={(e) => { setStatus(e.target.value); setPage(1) }} className="sm:w-44" aria-label="Filter by status">
            <option value="">All statuses</option>
            {['open', 'in_progress', 'pending', 'resolved', 'closed'].map((s) => <option key={s} value={s}>{titleCase(s)}</option>)}
          </Select>
        </Toolbar>
        {list.isLoading ? <SkeletonRows /> : list.isError ? <ErrorState message={errorMessage(list.error)} onRetry={() => list.refetch()} /> : list.data?.items.length ? (
          <>
            <Table head={['Ticket', 'Category', 'Priority', 'Status', 'Updated']}>
              {list.data.items.map((t) => (
                <tr key={t.id} className="hover:bg-slate-50 dark:hover:bg-navy-800/40">
                  <Td><Link to={`/app/tickets/${t.id}`} className="font-medium text-slate-900 hover:text-indigo-700 dark:text-slate-50">{t.subject}</Link><p className="font-mono text-xs text-slate-500">{t.ticket_number}</p></Td>
                  <Td>{titleCase(t.category)}</Td>
                  <Td><StatusBadge value={t.priority} /></Td>
                  <Td><StatusBadge value={t.status} /></Td>
                  <Td>{formatDate(t.updated_at)}</Td>
                </tr>
              ))}
            </Table>
            <Pagination page={list.data.page} pages={list.data.pages} total={list.data.total} onPage={setPage} />
          </>
        ) : <EmptyState icon={<TicketIcon className="h-6 w-6" />} title="No tickets found" description="Create a ticket or ask the assistant — it will open one if it can't help." action={<ButtonLink to="/app/tickets/new" size="sm">Create ticket</ButtonLink>} />}
      </Card>
    </div>
  )
}

export function TicketDetailPage({ admin }: { admin?: boolean }) {
  const { id } = useParams()
  return (
    <div className="mx-auto max-w-6xl">
      <Link to={admin ? '/admin/tickets' : '/app/tickets'} className="mb-4 inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-800 dark:hover:text-slate-50"><ArrowLeft className="h-4 w-4" /> Back to tickets</Link>
      <TicketView id={Number(id)} />
    </div>
  )
}

export function NewTicket() {
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const conversation = params.get('conversation')
  const [subject, setSubject] = useState(params.get('subject') ?? '')
  const [description, setDescription] = useState('')
  const [category, setCategory] = useState('general')
  const [priority, setPriority] = useState('')
  const [orderNumber, setOrderNumber] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const orders = useQuery({ queryKey: ['orders', 'all-small'], queryFn: () => api<Page<Order>>('/orders', { query: { page_size: 50 } }) })

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setError(null)
    if (description.trim().length < 10) return setError('Please describe the issue in at least 10 characters.')
    setLoading(true)
    try {
      const t = await api<Ticket>('/tickets', {
        method: 'POST',
        body: { subject, description, category, priority: priority || null, order_number: orderNumber || null, conversation_id: conversation ? Number(conversation) : null },
      })
      toast.success(`Ticket ${t.ticket_number} created`, 'Our support team has been notified.')
      navigate(`/app/tickets/${t.id}`)
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setLoading(false)
    }
  }
  return (
    <div className="mx-auto max-w-2xl">
      <Link to="/app/tickets" className="mb-4 inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-800 dark:hover:text-slate-50"><ArrowLeft className="h-4 w-4" /> Back</Link>
      <PageHeader title="Create a support ticket" description={conversation ? `Linked to conversation #${conversation}` : 'Tell us what’s going on and we’ll get back to you.'} />
      <Card className="p-6">
        <form onSubmit={submit} className="space-y-5">
          {error && <div role="alert" className="rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700 ring-1 ring-rose-200 dark:bg-rose-500/10 dark:text-rose-300">{error}</div>}
          <Field label="Subject">{(id) => <Input id={id} value={subject} onChange={(e) => setSubject(e.target.value)} required minLength={3} maxLength={200} />}</Field>
          <div className="grid gap-4 sm:grid-cols-3">
            <Field label="Category">{(id) => (
              <Select id={id} value={category} onChange={(e) => setCategory(e.target.value)}>
                {['general', 'order', 'billing', 'refund', 'technical', 'account'].map((c) => <option key={c} value={c}>{titleCase(c)}</option>)}
              </Select>
            )}</Field>
            <Field label="Priority" hint="Leave on auto to let us decide">{(id) => (
              <Select id={id} value={priority} onChange={(e) => setPriority(e.target.value)}>
                <option value="">Auto</option>
                {['low', 'medium', 'high', 'urgent'].map((c) => <option key={c} value={c}>{titleCase(c)}</option>)}
              </Select>
            )}</Field>
            <Field label="Related order">{(id) => (
              <Select id={id} value={orderNumber} onChange={(e) => setOrderNumber(e.target.value)}>
                <option value="">None</option>
                {orders.data?.items.map((o) => <option key={o.id} value={o.order_number}>{o.order_number}</option>)}
              </Select>
            )}</Field>
          </div>
          <Field label="Description">{(id) => <Textarea id={id} rows={6} value={description} onChange={(e) => setDescription(e.target.value)} required maxLength={5000} placeholder="What happened, what you expected, and anything you've already tried." />}</Field>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => navigate(-1)}>Cancel</Button>
            <Button type="submit" loading={loading}>Create ticket</Button>
          </div>
        </form>
      </Card>
    </div>
  )
}

import { useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Check, Package, ReceiptText, X } from 'lucide-react'
import { PageHeader, Pagination, SearchInput, Table, Td, Toolbar } from '../../components/ui/data'
import { ConfirmDialog, EmptyState, ErrorState } from '../../components/ui/overlay'
import { Button, Card, DemoBadge, Field, Select, SkeletonRows, StatusBadge, Textarea } from '../../components/ui/primitives'
import { useDebounce } from '../../hooks/useDebounce'
import { api, errorMessage } from '../../services/api'
import { toast } from '../../stores/ui'
import type { Order, Page, Refund } from '../../types/api'
import { formatDate, money, titleCase } from '../../utils/format'

export function AdminOrders() {
  const [params] = useSearchParams()
  const [q, setQ] = useState(params.get('q') ?? '')
  const [status, setStatus] = useState('')
  const [page, setPage] = useState(1)
  const [pending, setPending] = useState<{ order: Order; status: string } | null>(null)
  const dq = useDebounce(q)
  const qc = useQueryClient()
  const list = useQuery({ queryKey: ['orders', 'admin', { dq, status, page }], queryFn: () => api<Page<Order>>('/orders', { query: { q: dq, status, page, page_size: 20 } }) })
  const update = useMutation({
    mutationFn: ({ id, status: s }: { id: number; status: string }) => api(`/orders/${id}`, { method: 'PATCH', body: { status: s } }),
    onSuccess: () => { toast.success('Order updated'); setPending(null); qc.invalidateQueries({ queryKey: ['orders'] }) },
    onError: (e) => toast.error('Update failed', errorMessage(e)),
  })
  return (
    <div className="mx-auto max-w-7xl">
      <PageHeader refreshable title={<span className="flex items-center gap-3">Order management <DemoBadge /></span>} description="Demonstration orders across all customers. Status changes are audited." />
      <Card>
        <Toolbar>
          <SearchInput value={q} onChange={(v) => { setQ(v); setPage(1) }} placeholder="Search order number" className="sm:w-72" />
          <Select value={status} onChange={(e) => { setStatus(e.target.value); setPage(1) }} className="sm:w-44" aria-label="Status">
            <option value="">All statuses</option>{['processing', 'shipped', 'delivered', 'cancelled', 'returned'].map((s) => <option key={s} value={s}>{titleCase(s)}</option>)}
          </Select>
        </Toolbar>
        {list.isLoading ? <SkeletonRows /> : list.isError ? <ErrorState message={errorMessage(list.error)} onRetry={() => list.refetch()} /> : list.data?.items.length ? (
          <>
            <Table head={['Order', 'Customer', 'Placed', 'Total', 'Payment', 'Tracking', 'Status']}>
              {list.data.items.map((o) => (
                <tr key={o.id}>
                  <Td className="font-medium">{o.order_number}</Td>
                  <Td>{o.customer ? <Link to={`/admin/customers/${o.customer.user_id}`} className="hover:text-indigo-700">{o.customer.full_name}</Link> : '—'}</Td>
                  <Td>{formatDate(o.placed_at)}</Td>
                  <Td>{money(o.total_amount, o.currency)}</Td>
                  <Td><StatusBadge value={o.invoice?.status} /></Td>
                  <Td className="font-mono text-xs">{o.tracking_number ?? '—'}</Td>
                  <Td>
                    <Select value={o.status} onChange={(e) => setPending({ order: o, status: e.target.value })} className="h-8 w-36 text-xs" aria-label={`Status of ${o.order_number}`}>
                      {['processing', 'shipped', 'delivered', 'cancelled', 'returned'].map((s) => <option key={s} value={s}>{titleCase(s)}</option>)}
                    </Select>
                  </Td>
                </tr>
              ))}
            </Table>
            <Pagination page={list.data.page} pages={list.data.pages} total={list.data.total} onPage={setPage} />
          </>
        ) : <EmptyState icon={<Package className="h-6 w-6" />} title="No orders found" />}
      </Card>
      <ConfirmDialog open={!!pending} onClose={() => setPending(null)} loading={update.isPending}
        title={`Change ${pending?.order.order_number} to “${titleCase(pending?.status)}”?`} description="This updates a demo order's status and is recorded in the audit log."
        onConfirm={() => pending && update.mutate({ id: pending.order.id, status: pending.status })} />
    </div>
  )
}

export function AdminRefunds() {
  const [status, setStatus] = useState('pending')
  const [page, setPage] = useState(1)
  const [decision, setDecision] = useState<{ refund: Refund; decision: 'approved' | 'rejected' } | null>(null)
  const [note, setNote] = useState('')
  const qc = useQueryClient()
  const list = useQuery({ queryKey: ['refunds', 'admin', { status, page }], queryFn: () => api<Page<Refund>>('/refunds', { query: { status, page, page_size: 20 } }) })
  const decide = useMutation({
    mutationFn: () => api(`/refunds/${decision!.refund.id}`, { method: 'PATCH', body: { decision: decision!.decision, note, confirm: true } }),
    onSuccess: () => { toast.success(`Refund ${decision?.decision}`, 'The customer has been notified.'); setDecision(null); setNote(''); qc.invalidateQueries({ queryKey: ['refunds'] }); qc.invalidateQueries({ queryKey: ['dashboard'] }) },
    onError: (e) => toast.error('Decision failed', errorMessage(e)),
  })
  return (
    <div className="mx-auto max-w-7xl">
      <PageHeader refreshable title="Refund management" description="Review refund requests. Approval only records a decision — this demo never moves real money." />
      <Card>
        <Toolbar>
          <Select value={status} onChange={(e) => { setStatus(e.target.value); setPage(1) }} className="sm:w-44" aria-label="Status">
            <option value="">All</option>{['pending', 'approved', 'rejected'].map((s) => <option key={s} value={s}>{titleCase(s)}</option>)}
          </Select>
        </Toolbar>
        {list.isLoading ? <SkeletonRows /> : list.isError ? <ErrorState message={errorMessage(list.error)} onRetry={() => list.refetch()} /> : list.data?.items.length ? (
          <>
            <Table head={['Request', 'Customer', 'Order', 'Amount', 'Reason', 'Source', 'Status', '']}>
              {list.data.items.map((r) => (
                <tr key={r.id}>
                  <Td className="font-mono text-xs">{r.refund_number}<p className="font-sans text-[11px] text-slate-400">{formatDate(r.created_at, true)}</p></Td>
                  <Td>{r.customer?.full_name}</Td>
                  <Td>{r.order_number}</Td>
                  <Td className="font-medium">{money(r.amount)}</Td>
                  <Td className="max-w-xs"><p className="line-clamp-2 text-xs">{r.reason}</p></Td>
                  <Td>{titleCase(r.source)}</Td>
                  <Td><StatusBadge value={r.status} /></Td>
                  <Td className="whitespace-nowrap text-right">
                    {r.status === 'pending' ? (
                      <div className="flex justify-end gap-1">
                        <Button size="sm" icon={<Check className="h-3.5 w-3.5" />} onClick={() => setDecision({ refund: r, decision: 'approved' })}>Approve</Button>
                        <Button size="sm" variant="secondary" icon={<X className="h-3.5 w-3.5" />} onClick={() => setDecision({ refund: r, decision: 'rejected' })}>Reject</Button>
                      </div>
                    ) : <span className="text-xs text-slate-500">{r.decision_note ?? '—'}</span>}
                  </Td>
                </tr>
              ))}
            </Table>
            <Pagination page={list.data.page} pages={list.data.pages} total={list.data.total} onPage={setPage} />
          </>
        ) : <EmptyState icon={<ReceiptText className="h-6 w-6" />} title="No refund requests" />}
      </Card>
      <ConfirmDialog open={!!decision} onClose={() => setDecision(null)} onConfirm={() => decide.mutate()} loading={decide.isPending} danger={decision?.decision === 'rejected'}
        confirmLabel={decision?.decision === 'approved' ? 'Approve refund' : 'Reject refund'}
        title={`${decision?.decision === 'approved' ? 'Approve' : 'Reject'} ${decision?.refund.refund_number}?`}
        description={`${money(decision?.refund.amount)} for ${decision?.refund.order_number}. This is a sensitive action and is audited. No real payment is processed.`}>
        <Field label="Note to customer (optional)">{(id) => <Textarea id={id} rows={3} value={note} onChange={(e) => setNote(e.target.value)} maxLength={2000} />}</Field>
      </ConfirmDialog>
    </div>
  )
}

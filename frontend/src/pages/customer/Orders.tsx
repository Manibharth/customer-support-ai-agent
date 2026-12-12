import { useState, type FormEvent } from 'react'
import { Link, useParams } from 'react-router'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, CheckCircle2, Circle, Package, ReceiptText, RotateCcw, Truck, XCircle } from 'lucide-react'
import { KeyValue, PageHeader, Pagination, SearchInput, Table, Td, Toolbar } from '../../components/ui/data'
import { ConfirmDialog, EmptyState, ErrorState } from '../../components/ui/overlay'
import { Badge, Button, Card, CardHeader, DemoBadge, Field, Input, Select, Skeleton, SkeletonRows, StatusBadge, Textarea, ButtonLink } from '../../components/ui/primitives'
import { useDebounce } from '../../hooks/useDebounce'
import { api, errorMessage } from '../../services/api'
import { toast } from '../../stores/ui'
import type { Invoice, Order, Page, Refund } from '../../types/api'
import { cn, formatDate, money, titleCase } from '../../utils/format'

export default function Orders() {
  const [q, setQ] = useState('')
  const [status, setStatus] = useState('')
  const [page, setPage] = useState(1)
  const dq = useDebounce(q)
  const list = useQuery({ queryKey: ['orders', { dq, status, page }], queryFn: () => api<Page<Order>>('/orders', { query: { q: dq, status, page, page_size: 10 } }) })
  const invoices = useQuery({ queryKey: ['invoices'], queryFn: () => api<Page<Invoice> & { issues: string[] }>('/invoices', { query: { page_size: 20 } }) })
  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader refreshable title="Order history" description={<span className="flex items-center gap-2">Your orders and invoices <DemoBadge /></span>} />
      {invoices.data?.issues.length ? (
        <div className="mb-4 rounded-xl bg-amber-50 p-4 text-sm text-amber-900 ring-1 ring-amber-200 dark:bg-amber-500/10 dark:text-amber-200 dark:ring-amber-500/30" role="status">
          <p className="font-medium">Billing attention needed</p>
          <ul className="mt-1 list-disc pl-5">{invoices.data.issues.map((i) => <li key={i}>{i}</li>)}</ul>
        </div>
      ) : null}
      <Card>
        <Toolbar>
          <SearchInput value={q} onChange={(v) => { setQ(v); setPage(1) }} placeholder="Search order number" className="sm:w-72" />
          <Select value={status} onChange={(e) => { setStatus(e.target.value); setPage(1) }} className="sm:w-44" aria-label="Filter by status">
            <option value="">All statuses</option>
            {['processing', 'shipped', 'delivered', 'cancelled'].map((s) => <option key={s} value={s}>{titleCase(s)}</option>)}
          </Select>
        </Toolbar>
        {list.isLoading ? <SkeletonRows /> : list.isError ? <ErrorState message={errorMessage(list.error)} onRetry={() => list.refetch()} /> : list.data?.items.length ? (
          <>
            <Table head={['Order', 'Placed', 'Items', 'Total', 'Payment', 'Status']}>
              {list.data.items.map((o) => (
                <tr key={o.id} className="hover:bg-slate-50 dark:hover:bg-navy-800/40">
                  <Td><Link to={`/app/orders/${o.id}`} className="font-medium text-slate-900 hover:text-indigo-700 dark:text-slate-50">{o.order_number}</Link></Td>
                  <Td>{formatDate(o.placed_at)}</Td>
                  <Td className="max-w-xs truncate">{o.items.map((i) => `${i.product_name} ×${i.quantity}`).join(', ')}</Td>
                  <Td>{money(o.total_amount, o.currency)}</Td>
                  <Td><StatusBadge value={o.invoice?.status} /></Td>
                  <Td><StatusBadge value={o.status} /></Td>
                </tr>
              ))}
            </Table>
            <Pagination page={list.data.page} pages={list.data.pages} total={list.data.total} onPage={setPage} />
          </>
        ) : <EmptyState icon={<Package className="h-6 w-6" />} title="No orders found" />}
      </Card>
    </div>
  )
}

const STEPS = [
  { key: 'placed', label: 'Placed', icon: ReceiptText },
  { key: 'shipped', label: 'Shipped', icon: Truck },
  { key: 'delivered', label: 'Delivered', icon: CheckCircle2 },
]

function Timeline({ o }: { o: Order }) {
  if (o.status === 'cancelled') return <p className="flex items-center gap-2 text-sm text-slate-600"><XCircle className="h-5 w-5 text-slate-400" /> This order was cancelled. Cancelled orders are never charged.</p>
  const reached = { placed: true, shipped: ['shipped', 'delivered'].includes(o.status), delivered: o.status === 'delivered' } as Record<string, boolean>
  const dates: Record<string, string | null | undefined> = { placed: o.placed_at, shipped: o.shipped_at, delivered: o.delivered_at ?? o.estimated_delivery }
  return (
    <ol className="flex items-start">
      {STEPS.map((s, i) => (
        <li key={s.key} className="flex flex-1 flex-col items-center text-center">
          <div className="flex w-full items-center">
            <div className={cn('h-0.5 flex-1', i === 0 ? 'bg-transparent' : reached[s.key] ? 'bg-indigo-500' : 'bg-slate-200 dark:bg-navy-700')} />
            <span className={cn('flex h-9 w-9 items-center justify-center rounded-full', reached[s.key] ? 'bg-indigo-600 text-on-accent' : 'bg-slate-100 text-slate-400 dark:bg-navy-800')}>
              {reached[s.key] ? <s.icon className="h-4 w-4" /> : <Circle className="h-4 w-4" />}
            </span>
            <div className={cn('h-0.5 flex-1', i === STEPS.length - 1 ? 'bg-transparent' : reached[STEPS[i + 1].key] ? 'bg-indigo-500' : 'bg-slate-200 dark:bg-navy-700')} />
          </div>
          <p className="mt-2 text-xs font-medium">{s.label}</p>
          <p className="text-[11px] text-slate-500">{s.key === 'delivered' && o.status !== 'delivered' && o.estimated_delivery ? `ETA ${formatDate(o.estimated_delivery)}` : formatDate(dates[s.key])}</p>
        </li>
      ))}
    </ol>
  )
}

export function RefundForm({ order, onDone }: { order: Order; onDone: () => void }) {
  const [reason, setReason] = useState('')
  const [amount, setAmount] = useState(String(order.refund_eligibility?.max_refund_amount ?? order.total_amount))
  const [confirmOpen, setConfirmOpen] = useState(false)
  const [loading, setLoading] = useState(false)
  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (reason.trim().length < 5) return toast.error('Please give a reason (at least 5 characters).')
    setConfirmOpen(true)
  }
  const confirm = async () => {
    setLoading(true)
    try {
      const r = await api<Refund>('/refunds', { method: 'POST', body: { order_id: order.id, reason, amount: Number(amount), confirm: true } })
      toast.success(`Refund request ${r.refund_number} submitted`, 'Status: pending review')
      setConfirmOpen(false)
      onDone()
    } catch (err) {
      toast.error('Refund request failed', errorMessage(err))
    } finally {
      setLoading(false)
    }
  }
  return (
    <form onSubmit={submit} className="space-y-3">
      <Field label="Reason">{(id) => <Textarea id={id} rows={3} value={reason} onChange={(e) => setReason(e.target.value)} maxLength={2000} placeholder="Tell us why you'd like a refund" />}</Field>
      <Field label="Amount" hint={`Up to ${money(order.refund_eligibility?.max_refund_amount, order.currency)}`}>{(id) => <Input id={id} type="number" step="0.01" min="0.01" max={order.refund_eligibility?.max_refund_amount} value={amount} onChange={(e) => setAmount(e.target.value)} />}</Field>
      <Button type="submit" className="w-full" icon={<RotateCcw className="h-4 w-4" />}>Request refund</Button>
      <ConfirmDialog open={confirmOpen} onClose={() => setConfirmOpen(false)} onConfirm={confirm} loading={loading} confirmLabel="Submit request"
        title={`Request a refund of ${money(Number(amount), order.currency)}?`}
        description={`For order ${order.order_number}. Our team reviews every request; no money moves until it's approved (and never in this demo).`} />
    </form>
  )
}

export function OrderDetail() {
  const { id } = useParams()
  const qc = useQueryClient()
  const o = useQuery({ queryKey: ['order', id], queryFn: () => api<Order>(`/orders/${id}`) })
  if (o.isLoading) return <div className="mx-auto max-w-5xl space-y-4"><Skeleton className="h-8 w-48" /><Skeleton className="h-40" /></div>
  if (o.isError || !o.data) return <Card className="mx-auto max-w-5xl"><ErrorState message={errorMessage(o.error)} onRetry={() => o.refetch()} /></Card>
  const d = o.data
  const el = d.refund_eligibility
  return (
    <div className="mx-auto max-w-5xl">
      <Link to="/app/orders" className="mb-4 inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-800 dark:hover:text-slate-50"><ArrowLeft className="h-4 w-4" /> Back to orders</Link>
      <PageHeader title={<span className="flex items-center gap-3">{d.order_number} <StatusBadge value={d.status} /> {d.is_demo && <DemoBadge />}</span>} description={`Placed ${formatDate(d.placed_at, true)}`} />
      <div className="grid gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          <Card className="p-6"><Timeline o={d} /></Card>
          <Card>
            <CardHeader title="Items" />
            <Table head={['Product', 'SKU', 'Qty', 'Unit price', 'Subtotal']}>
              {d.items.map((i) => (
                <tr key={i.sku}><Td className="font-medium">{i.product_name}</Td><Td className="font-mono text-xs">{i.sku}</Td><Td>{i.quantity}</Td><Td>{money(i.unit_price, d.currency)}</Td><Td>{money(i.unit_price * i.quantity, d.currency)}</Td></tr>
              ))}
            </Table>
            <div className="flex justify-end border-t border-slate-100 px-5 py-3 text-sm font-semibold dark:border-navy-800">Total {money(d.total_amount, d.currency)}</div>
          </Card>
          <Card className="p-6">
            <KeyValue items={[
              ['Carrier', d.carrier ?? '—'],
              ['Tracking number', d.tracking_number ? <span className="font-mono">{d.tracking_number}</span> : 'Available once shipped'],
              ['Shipping address', d.shipping_address],
              ['Estimated delivery', formatDate(d.estimated_delivery)],
              ['Invoice', d.invoice ? <span className="flex items-center gap-2">{d.invoice.invoice_number} <StatusBadge value={d.invoice.status} /></span> : '—'],
              ['Payment method', d.invoice?.payment_method ?? '—'],
            ]} />
            {d.invoice?.failure_reason && <p className="mt-4 rounded-lg bg-rose-50 p-3 text-sm text-rose-700 dark:bg-rose-500/10 dark:text-rose-300">Payment failed: {d.invoice.failure_reason}</p>}
          </Card>
        </div>
        <div className="space-y-6">
          <Card className="p-5">
            <h3 className="text-sm font-semibold">Refund</h3>
            {d.refunds && d.refunds.length > 0 && (
              <ul className="mt-3 space-y-2">
                {d.refunds.map((r) => <li key={r.id} className="flex items-center justify-between text-sm"><span>{r.refund_number} · {money(r.amount)}</span><StatusBadge value={r.status} /></li>)}
              </ul>
            )}
            {el?.eligible ? (
              <div className="mt-3">
                <Badge tone="green">Eligible · {el.refund_window_days}-day window</Badge>
                <div className="mt-4"><RefundForm order={d} onDone={() => { qc.invalidateQueries({ queryKey: ['order', id] }); qc.invalidateQueries({ queryKey: ['refunds'] }) }} /></div>
              </div>
            ) : (
              <div className="mt-3 space-y-1 text-sm text-slate-600 dark:text-slate-300">
                <Badge tone="slate">Not eligible</Badge>
                <ul className="mt-2 list-disc space-y-1 pl-5 text-xs">{el?.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
              </div>
            )}
          </Card>
          <Card className="p-5">
            <h3 className="text-sm font-semibold">Questions about this order?</h3>
            <p className="mt-1 text-sm text-slate-500">The assistant can explain shipping, invoices and refunds.</p>
            <ButtonLink to="/app/chat" variant="outline" className="mt-3 w-full">Ask the assistant</ButtonLink>
          </Card>
        </div>
      </div>
    </div>
  )
}

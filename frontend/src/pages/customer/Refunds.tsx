import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { RotateCcw } from 'lucide-react'
import { PageHeader, Pagination, Table, Td } from '../../components/ui/data'
import { EmptyState, ErrorState, Modal } from '../../components/ui/overlay'
import { Button, Card, CardHeader, DemoBadge, Select, SkeletonRows, StatusBadge } from '../../components/ui/primitives'
import { api, errorMessage } from '../../services/api'
import type { Order, Page, Refund } from '../../types/api'
import { formatDate, money } from '../../utils/format'
import { RefundForm } from './Orders'

export default function Refunds() {
  const [page, setPage] = useState(1)
  const [open, setOpen] = useState(false)
  const [orderId, setOrderId] = useState<number | null>(null)
  const qc = useQueryClient()
  const list = useQuery({ queryKey: ['refunds', page], queryFn: () => api<Page<Refund>>('/refunds', { query: { page, page_size: 10 } }) })
  const delivered = useQuery({ queryKey: ['orders', 'delivered'], queryFn: () => api<Page<Order>>('/orders', { query: { status: 'delivered', page_size: 50 } }), enabled: open })
  const order = useQuery({ queryKey: ['order', String(orderId)], queryFn: () => api<Order>(`/orders/${orderId}`), enabled: !!orderId })

  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader refreshable title="Refund requests" description={<span className="flex items-center gap-2">Request and track refunds. Every request is reviewed by our team. <DemoBadge /></span>}
        actions={<Button icon={<RotateCcw className="h-4 w-4" />} onClick={() => { setOrderId(null); setOpen(true) }}>Request a refund</Button>} />
      <Card>
        <CardHeader title="Your requests" description="Refunds are paid to the original payment method within 5–10 business days after approval (simulated in this demo)." />
        {list.isLoading ? <SkeletonRows /> : list.isError ? <ErrorState message={errorMessage(list.error)} onRetry={() => list.refetch()} /> : list.data?.items.length ? (
          <>
            <Table head={['Request', 'Order', 'Amount', 'Reason', 'Status', 'Submitted', 'Decision']}>
              {list.data.items.map((r) => (
                <tr key={r.id}>
                  <Td className="font-mono text-xs">{r.refund_number}</Td>
                  <Td>{r.order_number}</Td>
                  <Td>{money(r.amount)}</Td>
                  <Td className="max-w-xs truncate" >{r.reason}</Td>
                  <Td><StatusBadge value={r.status} /></Td>
                  <Td>{formatDate(r.created_at)}</Td>
                  <Td className="max-w-xs text-xs">{r.decision_note ?? (r.status === 'pending' ? 'Awaiting review' : '—')}</Td>
                </tr>
              ))}
            </Table>
            <Pagination page={list.data.page} pages={list.data.pages} total={list.data.total} onPage={setPage} />
          </>
        ) : <EmptyState icon={<RotateCcw className="h-6 w-6" />} title="No refund requests" description="Delivered orders can be refunded within 30 days of delivery." />}
      </Card>

      <Modal open={open} onClose={() => setOpen(false)} title="Request a refund" description="Choose a delivered order. We'll check eligibility against the refund policy.">
        <div className="space-y-4">
          <Select value={orderId ?? ''} onChange={(e) => setOrderId(e.target.value ? Number(e.target.value) : null)} aria-label="Order">
            <option value="">Select an order…</option>
            {delivered.data?.items.map((o) => <option key={o.id} value={o.id}>{o.order_number} · {money(o.total_amount)} · delivered {formatDate(o.delivered_at)}</option>)}
          </Select>
          {delivered.data && delivered.data.items.length === 0 && <p className="text-sm text-slate-500">You have no delivered orders.</p>}
          {order.data && (order.data.refund_eligibility?.eligible ? (
            <RefundForm order={order.data} onDone={() => { setOpen(false); qc.invalidateQueries({ queryKey: ['refunds'] }) }} />
          ) : (
            <div className="rounded-lg bg-slate-50 p-3 text-sm dark:bg-navy-800">
              <p className="font-medium">This order isn't eligible:</p>
              <ul className="mt-1 list-disc pl-5 text-slate-600 dark:text-slate-300">{order.data.refund_eligibility?.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
            </div>
          ))}
        </div>
      </Modal>
    </div>
  )
}

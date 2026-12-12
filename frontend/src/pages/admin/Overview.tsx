import { useState } from 'react'
import { Link } from 'react-router'
import { useQuery } from '@tanstack/react-query'
import { Bot, Clock, Download, Headset, MessagesSquare, RotateCcw, Smile, Ticket, Users, CheckCircle2, Hourglass } from 'lucide-react'
import { Donut, SimpleBar, VolumeChart } from '../../components/charts/Charts'
import { PageHeader, StatCard } from '../../components/ui/data'
import { ErrorState } from '../../components/ui/overlay'
import { Button, Card, CardHeader, Input, Skeleton } from '../../components/ui/primitives'
import { api, downloadFile, errorMessage } from '../../services/api'
import { toast } from '../../stores/ui'
import type { DashboardData } from '../../types/api'
import { ms } from '../../utils/format'

export function useDateRange(days = 30) {
  const iso = (d: Date) => d.toISOString().slice(0, 10)
  const today = new Date()
  const [start, setStart] = useState(iso(new Date(today.getTime() - (days - 1) * 86400000)))
  const [end, setEnd] = useState(iso(today))
  return { start, end, setStart, setEnd }
}

export function DateRange({ r }: { r: ReturnType<typeof useDateRange> }) {
  const presets = [7, 30, 90]
  const iso = (d: Date) => d.toISOString().slice(0, 10)
  return (
    <div className="flex flex-wrap items-center gap-2">
      <div className="flex rounded-lg bg-white p-0.5 ring-1 ring-slate-200 dark:bg-navy-900 dark:ring-navy-700">
        {presets.map((p) => (
          <button key={p} onClick={() => { r.setStart(iso(new Date(Date.now() - (p - 1) * 86400000))); r.setEnd(iso(new Date())) }}
            className="rounded-md px-2.5 py-1 text-xs font-medium text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-navy-800">{p}d</button>
        ))}
      </div>
      <Input type="date" value={r.start} max={r.end} onChange={(e) => r.setStart(e.target.value)} className="h-9 w-40" aria-label="Start date" />
      <span className="text-slate-400">→</span>
      <Input type="date" value={r.end} min={r.start} onChange={(e) => r.setEnd(e.target.value)} className="h-9 w-40" aria-label="End date" />
    </div>
  )
}

export async function exportCsv(report: string, start: string, end: string) {
  try {
    await downloadFile('/admin/reports/export', { report, start, end }, `${report}.csv`)
    toast.success('Report exported')
  } catch (err) {
    toast.error('Export failed', errorMessage(err))
  }
}

export default function Overview() {
  const r = useDateRange(30)
  const q = useQuery({ queryKey: ['dashboard', r.start, r.end], queryFn: () => api<DashboardData>('/admin/dashboard', { query: { start: r.start, end: r.end } }), refetchInterval: 60000 })
  const data = q.data
  const t = data?.totals
  return (
    <div className="mx-auto max-w-7xl">
      <PageHeader refreshable eyebrow="Overview" title="Support operations" description="All metrics are calculated live from the database."
        actions={<><DateRange r={r} /><Button variant="secondary" icon={<Download className="h-4 w-4" />} onClick={() => exportCsv('daily_volume', r.start, r.end)}>Export CSV</Button></>} />
      {q.isError && <Card><ErrorState message={errorMessage(q.error)} onRetry={() => q.refetch()} /></Card>}
      {q.isLoading || !t || !data ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">{Array.from({ length: 8 }).map((_, i) => <Skeleton key={i} className="h-28" />)}</div>
      ) : (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <StatCard label="Total customers" value={t.total_customers} hint={`+${t.new_customers} in period`} icon={<Users className="h-5 w-5" />} />
            <StatCard label="Conversations" value={t.total_conversations} hint="in selected period" icon={<MessagesSquare className="h-5 w-5" />} tone="navy" />
            <StatCard label="Open tickets" value={t.open_tickets} hint={`${t.pending_tickets} pending customer`} icon={<Ticket className="h-5 w-5" />} tone="amber" />
            <StatCard label="Resolved tickets" value={t.resolved_tickets} hint={`${t.resolved_in_range} in period`} icon={<CheckCircle2 className="h-5 w-5" />} tone="green" />
            <StatCard label="AI resolution rate" value={`${t.ai_resolution_rate}%`} hint="answered without ticket/escalation" icon={<Bot className="h-5 w-5" />} tone="green" />
            <StatCard label="Human escalation rate" value={`${t.human_escalation_rate}%`} icon={<Headset className="h-5 w-5" />} tone="red" />
            <StatCard label="Avg AI response time" value={ms(t.avg_response_time_ms)} hint={t.avg_first_human_response_hours != null ? `Human first reply ${t.avg_first_human_response_hours}h` : undefined} icon={<Clock className="h-5 w-5" />} tone="navy" />
            <StatCard label="Customer satisfaction" value={t.csat_score != null ? `${t.csat_score}%` : '—'} hint={`${t.feedback_count} ratings${t.avg_rating ? ` · avg ${t.avg_rating}/5` : ''}`} icon={<Smile className="h-5 w-5" />} tone="green" />
          </div>

          <div className="mt-6 grid gap-6 xl:grid-cols-3">
            <Card className="xl:col-span-2">
              <CardHeader title="Daily volume" description="Conversations, tickets and escalations per day" />
              <div className="p-4"><VolumeChart data={data.daily_volume} /></div>
            </Card>
            <Card>
              <CardHeader title="Ticket priority" description="Tickets created in period" />
              <div className="p-4"><Donut data={data.ticket_priority} nameKey="priority" valueKey="count" colorBy="priority" /></div>
            </Card>
            <Card>
              <CardHeader title="Ticket status" description="Current, all time" />
              <div className="p-4"><SimpleBar data={data.ticket_status} x="status" y="count" /></div>
            </Card>
            <Card>
              <CardHeader title="Tickets by category" />
              <div className="p-4"><SimpleBar data={data.ticket_category} x="category" y="count" layout="vertical" /></div>
            </Card>
            <Card className="flex flex-col">
              <CardHeader title="Needs attention" />
              <ul className="flex-1 divide-y divide-slate-100 text-sm dark:divide-navy-800">
                <li><Link to="/admin/inbox" className="flex items-center justify-between px-5 py-3 hover:bg-slate-50 dark:hover:bg-navy-800/50"><span className="flex items-center gap-2"><Headset className="h-4 w-4 text-rose-500" />Human support inbox</span><span className="font-semibold">{t.open_tickets}</span></Link></li>
                <li><Link to="/admin/tickets?status=pending" className="flex items-center justify-between px-5 py-3 hover:bg-slate-50 dark:hover:bg-navy-800/50"><span className="flex items-center gap-2"><Hourglass className="h-4 w-4 text-amber-500" />Pending tickets</span><span className="font-semibold">{t.pending_tickets}</span></Link></li>
                <li><Link to="/admin/refunds" className="flex items-center justify-between px-5 py-3 hover:bg-slate-50 dark:hover:bg-navy-800/50"><span className="flex items-center gap-2"><RotateCcw className="h-4 w-4 text-indigo-500" />Refunds awaiting review</span><span className="font-semibold">{t.pending_refunds}</span></Link></li>
                <li><Link to="/admin/analytics" className="flex items-center justify-between px-5 py-3 hover:bg-slate-50 dark:hover:bg-navy-800/50"><span className="flex items-center gap-2"><Bot className="h-4 w-4 text-indigo-500" />AI agent performance</span><span className="text-xs text-indigo-700">View →</span></Link></li>
              </ul>
            </Card>
          </div>
        </>
      )}
    </div>
  )
}

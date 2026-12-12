import { useQuery } from '@tanstack/react-query'
import { Download, FileSpreadsheet } from 'lucide-react'
import { Donut, SimpleBar, VolumeChart } from '../../components/charts/Charts'
import { PageHeader, StatCard, Table, Td } from '../../components/ui/data'
import { EmptyState, ErrorState } from '../../components/ui/overlay'
import { Button, Card, CardHeader, Skeleton } from '../../components/ui/primitives'
import { api, errorMessage } from '../../services/api'
import type { AnalyticsData } from '../../types/api'
import { AGENT_LABELS, ms } from '../../utils/format'
import { DateRange, exportCsv, useDateRange } from './Overview'

const REPORTS = [
  ['tickets', 'Tickets'], ['conversations', 'Conversations'], ['daily_volume', 'Daily volume'], ['agent_performance', 'AI agent performance'], ['feedback', 'Customer feedback'],
]

export default function Analytics() {
  const r = useDateRange(30)
  const q = useQuery({ queryKey: ['analytics', r.start, r.end], queryFn: () => api<AnalyticsData>('/admin/analytics', { query: { start: r.start, end: r.end } }) })
  const d = q.data
  return (
    <div className="mx-auto max-w-7xl">
      <PageHeader refreshable eyebrow="Insights" title="Analytics & reports" description="Agent performance, retrieval quality and customer sentiment — computed from database records." actions={<DateRange r={r} />} />
      {q.isError && <Card><ErrorState message={errorMessage(q.error)} onRetry={() => q.refetch()} /></Card>}
      {q.isLoading || !d ? <div className="grid gap-4 md:grid-cols-4">{Array.from({ length: 8 }).map((_, i) => <Skeleton key={i} className="h-28" />)}</div> : (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <StatCard label="AI resolution rate" value={`${d.totals.ai_resolution_rate}%`} tone="green" />
            <StatCard label="Escalation rate" value={`${d.totals.human_escalation_rate}%`} tone="red" />
            <StatCard label="KB hit rate" value={`${d.knowledge.hit_rate}%`} hint={`${d.knowledge.searches} searches · avg top score ${d.knowledge.avg_top_score ?? '—'}`} />
            <StatCard label="CSAT" value={d.totals.csat_score != null ? `${d.totals.csat_score}%` : '—'} hint={`${d.totals.feedback_count} ratings`} tone="green" />
          </div>
          <div className="mt-6 grid gap-6 xl:grid-cols-3">
            <Card className="xl:col-span-2"><CardHeader title="Volume trend" /><div className="p-4"><VolumeChart data={d.daily_volume} keys={['conversations', 'messages', 'tickets']} /></div></Card>
            <Card><CardHeader title="Customer sentiment" description="Per customer message" /><div className="p-4"><Donut data={d.sentiment} nameKey="sentiment" valueKey="count" colorBy="sentiment" /></div></Card>
            <Card className="xl:col-span-2">
              <CardHeader title="AI agent performance" description="From agent step logs and response feedback" />
              {d.agent_performance.length ? (
                <Table head={['Agent', 'Steps', 'Responses', 'Avg latency', 'Success', 'Errors / denied / flagged', 'Positive feedback']}>
                  {d.agent_performance.map((a) => (
                    <tr key={a.agent}>
                      <Td className="font-medium">{AGENT_LABELS[a.agent] ?? a.agent}</Td><Td>{a.steps}</Td><Td>{a.responses}</Td><Td>{ms(a.avg_latency_ms)}</Td><Td>{a.success_rate}%</Td>
                      <Td>{a.errors} / {a.denied} / {a.flagged}</Td><Td>{a.positive_feedback_rate != null ? `${a.positive_feedback_rate}% (${a.feedback_count})` : '—'}</Td>
                    </tr>
                  ))}
                </Table>
              ) : <EmptyState title="No agent activity in this period" description="Chat with the assistant to generate data." />}
            </Card>
            <Card><CardHeader title="Intent distribution" /><div className="p-4">{d.intents.length ? <SimpleBar data={d.intents} x="intent" y="count" layout="vertical" height={280} /> : <EmptyState title="No data" />}</div></Card>
            <Card>
              <CardHeader title="Knowledge retrieval" />
              <dl className="grid grid-cols-2 gap-4 p-5 text-sm">
                <div><dt className="text-slate-500">Searches</dt><dd className="text-lg font-semibold">{d.knowledge.searches}</dd></div>
                <div><dt className="text-slate-500">With results</dt><dd className="text-lg font-semibold">{d.knowledge.searches_with_results}</dd></div>
                <div><dt className="text-slate-500">Avg top score</dt><dd className="text-lg font-semibold">{d.knowledge.avg_top_score ?? '—'}</dd></div>
                <div><dt className="text-slate-500">Avg latency</dt><dd className="text-lg font-semibold">{ms(d.knowledge.avg_latency_ms)}</dd></div>
              </dl>
              <div className="border-t border-slate-100 p-5 dark:border-navy-800">
                <p className="mb-2 text-xs font-medium uppercase tracking-wide text-slate-500">Most cited documents</p>
                {d.knowledge.top_documents.length ? <ul className="space-y-1.5 text-sm">{d.knowledge.top_documents.map((t) => <li key={t.title} className="flex justify-between"><span className="truncate">{t.title}</span><span className="font-medium">{t.citations}</span></li>)}</ul> : <p className="text-sm text-slate-500">No citations yet.</p>}
              </div>
            </Card>
            <Card><CardHeader title="Ticket priority" /><div className="p-4"><SimpleBar data={d.ticket_priority} x="priority" y="count" colorBy="priority" /></div></Card>
            <Card>
              <CardHeader title={<span className="flex items-center gap-2"><FileSpreadsheet className="h-4 w-4" /> CSV reports</span>} description={`${r.start} → ${r.end}`} />
              <ul className="divide-y divide-slate-100 dark:divide-navy-800">
                {REPORTS.map(([key, labelText]) => (
                  <li key={key} className="flex items-center justify-between px-5 py-2.5 text-sm">
                    {labelText}
                    <Button size="sm" variant="secondary" icon={<Download className="h-3.5 w-3.5" />} onClick={() => exportCsv(key, r.start, r.end)}>CSV</Button>
                  </li>
                ))}
              </ul>
            </Card>
          </div>
        </>
      )}
    </div>
  )
}

import type { ReactNode } from 'react'
import { ChevronLeft, ChevronRight, Search } from 'lucide-react'
import { cn } from '../../utils/format'
import { Button, Card, Input } from './primitives'
import { RefreshButton } from './menu'

export function PageHeader({ title, description, actions, eyebrow, refreshable }: { title: ReactNode; description?: ReactNode; actions?: ReactNode; eyebrow?: ReactNode; refreshable?: boolean }) {
  return (
    <div className="mb-6 flex flex-col gap-3 xl:flex-row xl:items-end xl:justify-between">
      <div className="min-w-0">
        {eyebrow && <div className="mb-1 text-xs font-medium uppercase tracking-wider text-slate-500 dark:text-slate-400">{eyebrow}</div>}
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900 dark:text-slate-50">{title}</h1>
        {description && <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">{description}</p>}
      </div>
      {(actions || refreshable) && <div className="flex flex-wrap items-center gap-2">{actions}{refreshable && <RefreshButton />}</div>}
    </div>
  )
}

export function StatCard({ label, value, hint, icon, tone = 'indigo' }: { label: string; value: ReactNode; hint?: ReactNode; icon?: ReactNode; tone?: 'indigo' | 'green' | 'amber' | 'red' | 'navy' }) {
  const toneCls = {
    indigo: 'bg-slate-100 text-slate-700 dark:bg-navy-800 dark:text-slate-200',
    green: 'bg-emerald-50 text-emerald-600 dark:bg-emerald-500/10 dark:text-emerald-300',
    amber: 'bg-amber-50 text-amber-600 dark:bg-amber-500/10 dark:text-amber-300',
    red: 'bg-rose-50 text-rose-600 dark:bg-rose-500/10 dark:text-rose-300',
    navy: 'bg-navy-100 text-navy-700 dark:bg-navy-700/40 dark:text-navy-200',
  }[tone]
  return (
    <Card className="p-5">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-xs font-medium uppercase tracking-wide text-slate-500 dark:text-slate-400">{label}</p>
          <p className="mt-2 text-2xl font-semibold tracking-tight text-slate-900 dark:text-slate-50">{value}</p>
          {hint && <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">{hint}</p>}
        </div>
        {icon && <div className={cn('rounded-lg p-2.5', toneCls)}>{icon}</div>}
      </div>
    </Card>
  )
}

export function Pagination({ page, pages, total, onPage }: { page: number; pages: number; total: number; onPage: (p: number) => void }) {
  if (total === 0) return null
  return (
    <nav className="flex items-center justify-between border-t border-slate-100 px-5 py-3 text-sm dark:border-navy-800" aria-label="Pagination">
      <span className="text-slate-500 dark:text-slate-400">
        Page <span className="font-medium text-slate-700 dark:text-slate-200">{page}</span> of {pages} · {total} total
      </span>
      <div className="flex gap-2">
        <Button variant="secondary" size="sm" disabled={page <= 1} onClick={() => onPage(page - 1)} icon={<ChevronLeft className="h-4 w-4" />}>Prev</Button>
        <Button variant="secondary" size="sm" disabled={page >= pages} onClick={() => onPage(page + 1)}>
          Next <ChevronRight className="h-4 w-4" />
        </Button>
      </div>
    </nav>
  )
}

export function SearchInput({ value, onChange, placeholder = 'Search…', className }: { value: string; onChange: (v: string) => void; placeholder?: string; className?: string }) {
  return (
    <div className={cn('relative', className)}>
      <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
      <Input value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder} className="pl-9" aria-label={placeholder} />
    </div>
  )
}

export function Toolbar({ children }: { children: ReactNode }) {
  return <div className="flex flex-col gap-2 border-b border-slate-100 p-4 sm:flex-row sm:flex-wrap sm:items-center dark:border-navy-800">{children}</div>
}

export function Table({ head, children }: { head: ReactNode[]; children: ReactNode }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[640px] text-left text-sm">
        <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-500 dark:bg-navy-950/40 dark:text-slate-400">
          <tr>{head.map((h, i) => <th key={i} scope="col" className="px-5 py-3 font-medium">{h}</th>)}</tr>
        </thead>
        <tbody className="divide-y divide-slate-100 dark:divide-navy-800">{children}</tbody>
      </table>
    </div>
  )
}

export function Td({ children, className }: { children?: ReactNode; className?: string }) {
  return <td className={cn('px-5 py-3 align-middle text-slate-700 dark:text-slate-300', className)}>{children}</td>
}

export function KeyValue({ items }: { items: [string, ReactNode][] }) {
  return (
    <dl className="grid grid-cols-1 gap-x-6 gap-y-3 sm:grid-cols-2">
      {items.map(([k, v]) => (
        <div key={k}>
          <dt className="text-xs font-medium uppercase tracking-wide text-slate-500 dark:text-slate-400">{k}</dt>
          <dd className="mt-0.5 text-sm text-slate-900 dark:text-slate-100">{v ?? '—'}</dd>
        </div>
      ))}
    </dl>
  )
}

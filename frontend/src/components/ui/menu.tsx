import { useEffect, useRef, useState, type ReactNode } from 'react'
import { useIsFetching, useQueryClient } from '@tanstack/react-query'
import { RefreshCw } from 'lucide-react'
import { cn } from '../../utils/format'
import { Button } from './primitives'

export interface MenuItem {
  label: string
  icon?: ReactNode
  onSelect: () => void
  danger?: boolean
  disabled?: boolean
}

/** Accessible dropdown menu: closes on outside click, Escape or selection. */
export function Menu({ label, trigger, items, align = 'right' }: { label: string; trigger: ReactNode; items: MenuItem[]; align?: 'left' | 'right' }) {
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const onDown = (e: MouseEvent) => box.current && !box.current.contains(e.target as Node) && setOpen(false)
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false)
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onDown)
      document.removeEventListener('keydown', onKey)
    }
  }, [open])
  return (
    <div ref={box} className="relative">
      <button type="button" onClick={() => setOpen((o) => !o)} aria-haspopup="menu" aria-expanded={open} aria-label={label}
        className="inline-flex h-8 items-center justify-center rounded-lg px-2 text-slate-500 hover:bg-slate-100 hover:text-slate-800 dark:text-slate-300 dark:hover:bg-navy-800">
        {trigger}
      </button>
      {open && (
        <div role="menu" className={cn('absolute top-9 z-40 min-w-48 overflow-hidden rounded-xl bg-white py-1 shadow-xl ring-1 ring-slate-200 dark:bg-navy-900 dark:ring-navy-700', align === 'right' ? 'right-0' : 'left-0')}>
          {items.map((it) => (
            <button key={it.label} type="button" role="menuitem" disabled={it.disabled}
              onClick={() => { setOpen(false); it.onSelect() }}
              className={cn('flex w-full items-center gap-2 px-4 py-2 text-left text-sm disabled:opacity-50',
                it.danger ? 'text-rose-600 hover:bg-rose-50 dark:hover:bg-rose-500/10' : 'hover:bg-slate-50 dark:hover:bg-navy-800')}>
              {it.icon}
              {it.label}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

/** Re-fetches every query on the current page (lists, metrics, charts). */
export function RefreshButton() {
  const qc = useQueryClient()
  const fetching = useIsFetching() > 0
  return (
    <Button variant="secondary" onClick={() => qc.refetchQueries({ type: 'active' })} disabled={fetching}
      icon={<RefreshCw className={cn('h-4 w-4', fetching && 'animate-spin')} />} aria-label="Refresh data">
      Refresh
    </Button>
  )
}

import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Bell, FileText, LogOut, Menu, MessageSquare, Moon, Package, Search, Sun, Ticket, User as UserIcon } from 'lucide-react'
import { api } from '../../services/api'
import { useAuth } from '../../hooks/useAuth'
import { useDebounce } from '../../hooks/useDebounce'
import { useUIStore } from '../../stores/ui'
import type { Notification, Page } from '../../types/api'
import { cn, timeAgo } from '../../utils/format'
import { Avatar, Badge } from '../ui/primitives'

function useOutside(ref: React.RefObject<HTMLElement | null>, onOut: () => void) {
  useEffect(() => {
    const h = (e: MouseEvent) => ref.current && !ref.current.contains(e.target as Node) && onOut()
    document.addEventListener('mousedown', h)
    return () => document.removeEventListener('mousedown', h)
  }, [ref, onOut])
}

const RESULT_ICONS: Record<string, typeof Ticket> = { ticket: Ticket, order: Package, conversation: MessageSquare, article: FileText }

function GlobalSearch() {
  const [q, setQ] = useState('')
  const [open, setOpen] = useState(false)
  const dq = useDebounce(q.trim(), 250)
  const box = useRef<HTMLDivElement>(null)
  const navigate = useNavigate()
  useOutside(box, () => setOpen(false))
  const { data, isFetching } = useQuery({
    queryKey: ['search', dq],
    queryFn: () => api<{ results: { type: string; title: string; link: string }[] }>('/search', { query: { q: dq } }),
    enabled: dq.length >= 2,
  })
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        box.current?.querySelector('input')?.focus()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])
  return (
    <div ref={box} className="relative hidden w-full max-w-md md:block">
      <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
      <input
        value={q}
        onChange={(e) => { setQ(e.target.value); setOpen(true) }}
        onFocus={() => setOpen(true)}
        placeholder="Search tickets, orders, conversations, articles…"
        aria-label="Global search"
        className="h-9 w-full rounded-lg border border-slate-200 bg-slate-50 pl-9 pr-14 text-sm placeholder:text-slate-400 focus:border-indigo-400 focus:bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500/20 dark:border-navy-700 dark:bg-navy-900 dark:focus:bg-navy-900"
      />
      <kbd className="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2 rounded border border-slate-200 px-1.5 text-[10px] text-slate-400 dark:border-navy-700">⌘K</kbd>
      {open && dq.length >= 2 && (
        <div className="absolute left-0 right-0 top-11 z-40 overflow-hidden rounded-xl bg-white shadow-xl ring-1 ring-slate-200 dark:bg-navy-900 dark:ring-navy-700">
          {isFetching && !data ? (
            <p className="p-4 text-sm text-slate-500">Searching…</p>
          ) : data?.results.length ? (
            <ul className="max-h-80 overflow-y-auto py-1">
              {data.results.map((r, i) => {
                const Icon = RESULT_ICONS[r.type] ?? FileText
                return (
                  <li key={i}>
                    <button onClick={() => { setOpen(false); setQ(''); navigate(r.link) }} className="flex w-full items-center gap-3 px-4 py-2 text-left text-sm hover:bg-slate-50 dark:hover:bg-navy-800">
                      <Icon className="h-4 w-4 text-slate-400" />
                      <span className="flex-1 truncate">{r.title}</span>
                      <Badge>{r.type}</Badge>
                    </button>
                  </li>
                )
              })}
            </ul>
          ) : (
            <p className="p-4 text-sm text-slate-500">No results for “{dq}”.</p>
          )}
        </div>
      )}
    </div>
  )
}

function NotificationCenter() {
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  const qc = useQueryClient()
  const navigate = useNavigate()
  useOutside(box, () => setOpen(false))
  const count = useQuery({ queryKey: ['notifications', 'count'], queryFn: () => api<{ unread: number }>('/notifications/unread-count'), refetchInterval: 20000 })
  const list = useQuery({ queryKey: ['notifications', 'list'], queryFn: () => api<Page<Notification>>('/notifications', { query: { page_size: 12 } }), enabled: open })
  const readAll = useMutation({
    mutationFn: () => api('/notifications/read-all', { method: 'POST' }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['notifications'] }),
  })
  const openOne = async (n: Notification) => {
    setOpen(false)
    if (!n.is_read) {
      await api(`/notifications/${n.id}/read`, { method: 'POST' }).catch(() => undefined)
      qc.invalidateQueries({ queryKey: ['notifications'] })
    }
    if (n.link) navigate(n.link)
  }
  const unread = count.data?.unread ?? 0
  return (
    <div ref={box} className="relative">
      <button onClick={() => setOpen((o) => !o)} className="relative rounded-lg p-2 text-slate-500 hover:bg-slate-100 hover:text-slate-700 dark:text-slate-300 dark:hover:bg-navy-800" aria-label={`Notifications (${unread} unread)`}>
        <Bell className="h-5 w-5" />
        {unread > 0 && <span className="absolute right-1 top-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-rose-500 px-1 text-[10px] font-semibold text-white">{unread > 9 ? '9+' : unread}</span>}
      </button>
      {open && (
        <div className="absolute right-0 top-11 z-40 w-[22rem] max-w-[calc(100vw-2rem)] overflow-hidden rounded-xl bg-white shadow-xl ring-1 ring-slate-200 dark:bg-navy-900 dark:ring-navy-700">
          <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3 dark:border-navy-800">
            <p className="text-sm font-semibold">Notifications</p>
            <button onClick={() => readAll.mutate()} className="text-xs font-medium text-indigo-700 hover:underline dark:text-indigo-300" disabled={!unread}>Mark all read</button>
          </div>
          <ul className="max-h-96 divide-y divide-slate-100 overflow-y-auto dark:divide-navy-800">
            {list.isLoading && <li className="p-4 text-sm text-slate-500">Loading…</li>}
            {list.data?.items.length === 0 && <li className="p-6 text-center text-sm text-slate-500">You're all caught up.</li>}
            {list.data?.items.map((n) => (
              <li key={n.id}>
                <button onClick={() => openOne(n)} className={cn('flex w-full gap-3 px-4 py-3 text-left hover:bg-slate-50 dark:hover:bg-navy-800', !n.is_read && 'bg-indigo-50/50 dark:bg-indigo-500/5')}>
                  <span className={cn('mt-1.5 h-2 w-2 shrink-0 rounded-full', n.is_read ? 'bg-transparent' : 'bg-indigo-500')} />
                  <span className="min-w-0">
                    <span className="block text-sm font-medium text-slate-900 dark:text-slate-50">{n.title}</span>
                    {n.body && <span className="block truncate text-xs text-slate-500 dark:text-slate-400">{n.body}</span>}
                    <span className="text-[11px] text-slate-400">{timeAgo(n.created_at)}</span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}

function UserMenu() {
  const { user, logout } = useAuth()
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  useOutside(box, () => setOpen(false))
  const profile = user?.role === 'customer' ? '/app/profile' : '/admin/settings'
  return (
    <div ref={box} className="relative">
      <button onClick={() => setOpen((o) => !o)} className="flex items-center gap-2 rounded-lg p-1 pr-2 hover:bg-slate-100 dark:hover:bg-navy-800" aria-haspopup="menu" aria-expanded={open} aria-label="Account menu">
        <Avatar name={user?.full_name} />
        <span className="hidden max-w-[10rem] truncate text-sm font-medium lg:block">{user?.full_name}</span>
      </button>
      {open && (
        <div role="menu" className="absolute right-0 top-11 z-40 w-60 overflow-hidden rounded-xl bg-white py-1 shadow-xl ring-1 ring-slate-200 dark:bg-navy-900 dark:ring-navy-700">
          <div className="border-b border-slate-100 px-4 py-3 dark:border-navy-800">
            <p className="truncate text-sm font-medium">{user?.full_name}</p>
            <p className="truncate text-xs text-slate-500">{user?.email}</p>
            <Badge tone="indigo" className="mt-2 capitalize">{user?.role === 'agent' ? 'Support agent' : user?.role}</Badge>
          </div>
          <Link role="menuitem" to={profile} onClick={() => setOpen(false)} className="flex items-center gap-2 px-4 py-2 text-sm hover:bg-slate-50 dark:hover:bg-navy-800">
            <UserIcon className="h-4 w-4" /> {user?.role === 'customer' ? 'Profile settings' : 'Settings'}
          </Link>
          <button role="menuitem" onClick={logout} className="flex w-full items-center gap-2 px-4 py-2 text-sm text-rose-600 hover:bg-rose-50 dark:hover:bg-rose-500/10">
            <LogOut className="h-4 w-4" /> Sign out
          </button>
        </div>
      )}
    </div>
  )
}

export function Topbar() {
  const { theme, toggleTheme, setMobileNav } = useUIStore()
  return (
    <header className="sticky top-0 z-30 flex h-16 items-center gap-3 border-b border-slate-200 bg-white/85 px-4 backdrop-blur lg:px-6 dark:border-navy-800 dark:bg-navy-950/85">
      <button className="rounded-lg p-2 text-slate-500 hover:bg-slate-100 lg:hidden dark:hover:bg-navy-800" onClick={() => setMobileNav(true)} aria-label="Open navigation">
        <Menu className="h-5 w-5" />
      </button>
      <GlobalSearch />
      <div className="ml-auto flex items-center gap-1">
        <button onClick={toggleTheme} className="rounded-lg p-2 text-slate-500 hover:bg-slate-100 hover:text-slate-700 dark:text-slate-300 dark:hover:bg-navy-800" aria-label={`Switch to ${theme === 'dark' ? 'light' : 'dark'} mode`}>
          {theme === 'dark' ? <Sun className="h-5 w-5" /> : <Moon className="h-5 w-5" />}
        </button>
        <NotificationCenter />
        <UserMenu />
      </div>
    </header>
  )
}

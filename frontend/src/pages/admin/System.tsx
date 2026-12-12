import { useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Check, ChevronDown, Copy, FileClock, KeyRound, ShieldCheck, UserPlus } from 'lucide-react'
import { BrandPalettePicker } from '../../components/BrandPalettePicker'
import { SettingsForm } from '../../components/SettingsForm'
import { PageHeader, Pagination, SearchInput, Table, Td, Toolbar } from '../../components/ui/data'
import { ConfirmDialog, EmptyState, ErrorState, Modal } from '../../components/ui/overlay'
import { Avatar, Badge, Button, Card, CardHeader, Field, Input, Select, SkeletonRows, StatusBadge } from '../../components/ui/primitives'
import { useDebounce } from '../../hooks/useDebounce'
import { api, errorMessage } from '../../services/api'
import { useAuthStore } from '../../stores/auth'
import { toast } from '../../stores/ui'
import type { Page, User } from '../../types/api'
import { cn, formatDate, ms, timeAgo } from '../../utils/format'
import { passwordProblems } from '../public/Auth'

export function Users() {
  const me = useAuthStore((s) => s.user)
  const qc = useQueryClient()
  const [q, setQ] = useState('')
  const [role, setRole] = useState('')
  const [page, setPage] = useState(1)
  const [creating, setCreating] = useState(false)
  const [form, setForm] = useState({ full_name: '', email: '', password: '', role: 'agent' })
  const [change, setChange] = useState<{ user: User; role?: string; is_active?: boolean } | null>(null)
  const dq = useDebounce(q)
  const list = useQuery({ queryKey: ['users', { dq, role, page }], queryFn: () => api<Page<User>>('/admin/users', { query: { q: dq, role, page, page_size: 20 } }) })
  const create = useMutation({
    mutationFn: () => api('/admin/users', { method: 'POST', body: form }),
    onSuccess: () => { toast.success('Staff account created'); setCreating(false); setForm({ full_name: '', email: '', password: '', role: 'agent' }); qc.invalidateQueries({ queryKey: ['users'] }) },
    onError: (e) => toast.error('Could not create user', errorMessage(e)),
  })
  const [resetLink, setResetLink] = useState<{ user: User; url: string; expires_at: string } | null>(null)
  const [copied, setCopied] = useState(false)
  const makeLink = useMutation({
    mutationFn: (u: User) => api<{ reset_url: string; expires_at: string }>(`/admin/users/${u.id}/reset-link`, { method: 'POST' }).then((d) => ({ user: u, url: d.reset_url, expires_at: d.expires_at })),
    onSuccess: (d) => { setCopied(false); setResetLink(d) },
    onError: (e) => toast.error('Could not create reset link', errorMessage(e)),
  })
  const copyLink = async () => {
    try { await navigator.clipboard.writeText(resetLink!.url); setCopied(true) } catch { toast.error('Copy failed', 'Select the link and copy it manually.') }
  }
  const patch = useMutation({
    mutationFn: () => api(`/admin/users/${change!.user.id}`, { method: 'PATCH', body: { role: change!.role, is_active: change!.is_active, confirm: true } }),
    onSuccess: () => { toast.success('User updated'); setChange(null); qc.invalidateQueries({ queryKey: ['users'] }) },
    onError: (e) => toast.error('Update failed', errorMessage(e)),
  })
  const submit = (e: FormEvent) => {
    e.preventDefault()
    const issue = passwordProblems(form.password)
    if (issue) return toast.error('Weak password', issue)
    create.mutate()
  }
  return (
    <div className="mx-auto max-w-7xl">
      <PageHeader refreshable title="Users & roles" description="Role-based access: customers, support agents and administrators." actions={<Button icon={<UserPlus className="h-4 w-4" />} onClick={() => setCreating(true)}>Add staff member</Button>} />
      <Card>
        <Toolbar>
          <SearchInput value={q} onChange={(v) => { setQ(v); setPage(1) }} placeholder="Search name or email" className="sm:w-72" />
          <Select value={role} onChange={(e) => { setRole(e.target.value); setPage(1) }} className="sm:w-44" aria-label="Role">
            <option value="">All roles</option><option value="customer">Customers</option><option value="agent">Support agents</option><option value="admin">Administrators</option>
          </Select>
        </Toolbar>
        {list.isLoading ? <SkeletonRows /> : list.isError ? <ErrorState message={errorMessage(list.error)} onRetry={() => list.refetch()} /> : list.data?.items.length ? (
          <>
            <Table head={['User', 'Role', 'Status', 'Last login', 'Joined', '']}>
              {list.data.items.map((u) => (
                <tr key={u.id}>
                  <Td><span className="flex items-center gap-3"><Avatar name={u.full_name} /><span><span className="block font-medium text-slate-900 dark:text-slate-50">{u.full_name}</span><span className="text-xs text-slate-500">{u.email}</span></span></span></Td>
                  <Td>
                    {u.role === 'customer' || u.id === me?.id ? <Badge tone={u.role === 'admin' ? 'violet' : u.role === 'agent' ? 'indigo' : 'slate'}>{u.role}</Badge> : (
                      <Select value={u.role} onChange={(e) => setChange({ user: u, role: e.target.value })} className="h-8 w-36 text-xs" aria-label={`Role of ${u.full_name}`}>
                        <option value="agent">agent</option><option value="admin">admin</option>
                      </Select>
                    )}
                  </Td>
                  <Td><Badge tone={u.is_active ? 'green' : 'red'}>{u.is_active ? 'active' : 'disabled'}</Badge></Td>
                  <Td>{timeAgo(u.last_login_at)}</Td>
                  <Td>{formatDate(u.created_at)}</Td>
                  <Td className="whitespace-nowrap text-right">
                    <span className="inline-flex gap-2">
                      {u.is_active && <Button size="sm" variant="ghost" icon={<KeyRound className="h-3.5 w-3.5" />} loading={makeLink.isPending && makeLink.variables?.id === u.id} onClick={() => makeLink.mutate(u)}>Reset link</Button>}
                      {u.id !== me?.id && <Button size="sm" variant={u.is_active ? 'secondary' : 'outline'} onClick={() => setChange({ user: u, is_active: !u.is_active })}>{u.is_active ? 'Deactivate' : 'Activate'}</Button>}
                    </span>
                  </Td>
                </tr>
              ))}
            </Table>
            <Pagination page={list.data.page} pages={list.data.pages} total={list.data.total} onPage={setPage} />
          </>
        ) : <EmptyState title="No users found" />}
      </Card>
      <Modal open={creating} onClose={() => setCreating(false)} title="Add a staff member" description="Create a support agent or administrator account. Share the password securely; they should change it after first login."
        footer={<><Button variant="secondary" onClick={() => setCreating(false)}>Cancel</Button><Button onClick={submit} loading={create.isPending}>Create account</Button></>}>
        <form onSubmit={submit} className="space-y-4">
          <Field label="Full name">{(id) => <Input id={id} value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} />}</Field>
          <Field label="Email">{(id) => <Input id={id} type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />}</Field>
          <Field label="Temporary password" hint="10+ chars, three of: lowercase, uppercase, number, symbol">{(id) => <Input id={id} type="password" autoComplete="new-password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />}</Field>
          <Field label="Role">{(id) => <Select id={id} value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}><option value="agent">Support agent</option><option value="admin">Administrator</option></Select>}</Field>
        </form>
      </Modal>
      <Modal open={!!resetLink} onClose={() => setResetLink(null)} title={`Password reset link for ${resetLink?.user.full_name ?? ''}`}
        description="Share it privately (not in a public channel). It works once and expires in 30 minutes. Creating a new link cancels older ones."
        footer={<Button onClick={() => setResetLink(null)}>Done</Button>}>
        <div className="flex items-center gap-2">
          <code data-testid="reset-link" className="flex-1 break-all rounded-lg bg-slate-100 p-3 font-mono text-xs dark:bg-navy-800">{resetLink?.url}</code>
          <Button variant="secondary" size="icon" onClick={copyLink} aria-label="Copy reset link">{copied ? <Check className="h-4 w-4 text-emerald-500" /> : <Copy className="h-4 w-4" />}</Button>
        </div>
      </Modal>
      <ConfirmDialog open={!!change} onClose={() => setChange(null)} onConfirm={() => patch.mutate()} loading={patch.isPending} danger={change?.is_active === false || change?.role === 'admin'}
        title={change?.role ? `Change ${change.user.full_name}'s role to ${change.role}?` : `${change?.is_active ? 'Activate' : 'Deactivate'} ${change?.user.full_name}?`}
        description={change?.is_active === false ? 'They will be signed out everywhere and cannot log in until reactivated.' : 'Permissions change immediately. This action is audited.'} />
    </div>
  )
}

function JsonCell({ value }: { value: unknown }) {
  const [open, setOpen] = useState(false)
  if (!value || (typeof value === 'object' && !Object.keys(value as object).length)) return <span className="text-slate-400">—</span>
  return (
    <div>
      <button onClick={() => setOpen((o) => !o)} className="inline-flex items-center gap-1 text-xs text-indigo-700 dark:text-indigo-300">details <ChevronDown className={cn('h-3 w-3', open && 'rotate-180')} /></button>
      {open && <pre className="mt-1 max-w-md overflow-x-auto rounded bg-slate-50 p-2 text-[11px] dark:bg-navy-950">{JSON.stringify(value, null, 2)}</pre>}
    </div>
  )
}

export function Logs() {
  const [type, setType] = useState<'audit' | 'agent'>('audit')
  const [q, setQ] = useState('')
  const [status, setStatus] = useState('')
  const [page, setPage] = useState(1)
  const dq = useDebounce(q)
  const list = useQuery({ queryKey: ['logs', { type, dq, status, page }], queryFn: () => api<Page<Record<string, unknown>>>('/admin/logs', { query: { type, q: dq, status, page, page_size: 25 } }), refetchInterval: 15000 })
  return (
    <div className="mx-auto max-w-7xl">
      <PageHeader refreshable title="System logs" description="Audit trail of security-relevant actions and step-by-step AI agent logs (sensitive values redacted)." />
      <Card>
        <Toolbar>
          <div className="flex rounded-lg bg-slate-100 p-0.5 dark:bg-navy-800" role="tablist">
            {(['audit', 'agent'] as const).map((t) => (
              <button key={t} role="tab" aria-selected={type === t} onClick={() => { setType(t); setPage(1); setStatus('') }} className={cn('rounded-md px-3 py-1.5 text-sm font-medium', type === t ? 'bg-white shadow-sm dark:bg-navy-900' : 'text-slate-500')}>
                {t === 'audit' ? <span className="flex items-center gap-1.5"><ShieldCheck className="h-4 w-4" />Audit log</span> : <span className="flex items-center gap-1.5"><FileClock className="h-4 w-4" />AI agent log</span>}
              </button>
            ))}
          </div>
          <SearchInput value={q} onChange={(v) => { setQ(v); setPage(1) }} placeholder={type === 'audit' ? 'Search action or resource' : 'Search agent, step, tool'} className="sm:w-72" />
          <Select value={status} onChange={(e) => { setStatus(e.target.value); setPage(1) }} className="sm:w-40" aria-label="Status">
            <option value="">Any status</option>{(type === 'audit' ? ['success', 'failure', 'denied', 'flagged'] : ['success', 'error', 'denied', 'flagged']).map((s) => <option key={s} value={s}>{s}</option>)}
          </Select>
        </Toolbar>
        {list.isLoading ? <SkeletonRows /> : list.isError ? <ErrorState message={errorMessage(list.error)} onRetry={() => list.refetch()} /> : list.data?.items.length ? (
          <>
            {type === 'audit' ? (
              <Table head={['Time', 'Action', 'Actor', 'Resource', 'Status', 'IP', 'Details']}>
                {list.data.items.map((r) => (
                  <tr key={String(r.id)}>
                    <Td className="whitespace-nowrap text-xs">{formatDate(r.created_at as string, true)}</Td>
                    <Td className="font-mono text-xs">{String(r.action)}</Td>
                    <Td className="text-xs">{r.actor_id ? `#${r.actor_id} (${r.actor_role ?? '?'})` : 'anonymous'}</Td>
                    <Td className="text-xs">{r.resource_type ? `${r.resource_type}:${r.resource_id}` : '—'}</Td>
                    <Td><StatusBadge value={String(r.status)} /></Td>
                    <Td className="font-mono text-xs">{String(r.ip_address ?? '—')}</Td>
                    <Td><JsonCell value={r.details} /></Td>
                  </tr>
                ))}
              </Table>
            ) : (
              <Table head={['Time', 'Agent', 'Step', 'Tool', 'Intent', 'Status', 'Latency', 'I/O']}>
                {list.data.items.map((r) => (
                  <tr key={String(r.id)}>
                    <Td className="whitespace-nowrap text-xs">{formatDate(r.created_at as string, true)}</Td>
                    <Td className="text-xs font-medium">{String(r.agent)}</Td>
                    <Td className="font-mono text-xs">{String(r.step)}</Td>
                    <Td className="font-mono text-xs">{String(r.tool ?? '—')}</Td>
                    <Td className="text-xs">{String(r.intent ?? '—')}</Td>
                    <Td><StatusBadge value={String(r.status)} /></Td>
                    <Td className="text-xs">{ms(r.latency_ms as number | null)}</Td>
                    <Td><JsonCell value={{ input: r.input, output: r.output, error: r.error }} /></Td>
                  </tr>
                ))}
              </Table>
            )}
            <Pagination page={list.data.page} pages={list.data.pages} total={list.data.total} onPage={setPage} />
          </>
        ) : <EmptyState icon={<FileClock className="h-6 w-6" />} title="No log entries" />}
      </Card>
    </div>
  )
}

export function AppSettings() {
  return (
    <div className="mx-auto max-w-5xl">
      <PageHeader title="Application settings" description="Runtime configuration stored in the database. Secrets stay in environment variables and are never shown here." />
      <div className="space-y-6">
        <Card>
          <CardHeader title="Website colour palette" description="From the Premium Website Colour Combos guide: 60% background, 30% text, 10% accent for buttons and links. Every palette is WCAG AA checked in light and dark mode." />
          <div className="p-5"><BrandPalettePicker /></div>
        </Card>
        <Card><CardHeader title="General" /><div className="p-5"><SettingsForm keys={['app.company_name', 'app.support_email', 'app.demo_orders_on_signup']} /></div></Card>
        <Card><CardHeader title="Refunds" description="Eligibility rules used by the refund agent and the refund API" /><div className="p-5"><SettingsForm keys={['refund.window_days', 'refund.max_auto_eligible_amount']} /></div></Card>
        <Card><CardHeader title="Tickets" /><div className="p-5"><SettingsForm keys={['tickets.default_priority']} /></div></Card>
      </div>
    </div>
  )
}

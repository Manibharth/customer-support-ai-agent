import { useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, Check, Copy, KeyRound, Plus } from 'lucide-react'
import { PageHeader, Pagination, Table, Td, Toolbar } from '../../components/ui/data'
import { ConfirmDialog, EmptyState, ErrorState, Modal } from '../../components/ui/overlay'
import { Badge, Button, Card, Field, Input, Select, SkeletonRows } from '../../components/ui/primitives'
import { api, errorMessage } from '../../services/api'
import { useAuthStore } from '../../stores/auth'
import { toast } from '../../stores/ui'
import type { ApiKeyItem, Page, User } from '../../types/api'
import { formatDate, timeAgo } from '../../utils/format'

const EXPIRY = [
  { label: '30 days', value: '30' },
  { label: '90 days (recommended)', value: '90' },
  { label: '1 year', value: '365' },
  { label: 'Never', value: '' },
]

export default function ApiKeys() {
  const me = useAuthStore((s) => s.user)
  const qc = useQueryClient()
  const [status, setStatus] = useState<'all' | 'active' | 'revoked'>('active')
  const [page, setPage] = useState(1)
  const [creating, setCreating] = useState(false)
  const [form, setForm] = useState({ name: '', user_id: '', access: 'read', expires: '90' })
  const [created, setCreated] = useState<(ApiKeyItem & { key: string }) | null>(null)
  const [copied, setCopied] = useState(false)
  const [revoke, setRevoke] = useState<ApiKeyItem | null>(null)

  const list = useQuery({ queryKey: ['api-keys', status, page], queryFn: () => api<Page<ApiKeyItem>>('/admin/api-keys', { query: { status, page, page_size: 20 } }) })
  const users = useQuery({ queryKey: ['users', 'for-keys'], queryFn: () => api<Page<User>>('/admin/users', { query: { page_size: 100 } }), enabled: creating })

  const create = useMutation({
    mutationFn: () => api<ApiKeyItem & { key: string }>('/admin/api-keys', {
      method: 'POST',
      body: { name: form.name, user_id: form.user_id ? Number(form.user_id) : null, access: form.access, expires_in_days: form.expires ? Number(form.expires) : null },
    }),
    onSuccess: (d) => {
      setCreating(false)
      setCreated(d)
      setCopied(false)
      setForm({ name: '', user_id: '', access: 'read', expires: '90' })
      qc.invalidateQueries({ queryKey: ['api-keys'] })
    },
    onError: (e) => toast.error('Could not create key', errorMessage(e)),
  })
  const doRevoke = useMutation({
    mutationFn: (id: number) => api(`/admin/api-keys/${id}`, { method: 'DELETE', query: { confirm: true } }),
    onSuccess: () => { toast.success('API key revoked'); setRevoke(null); qc.invalidateQueries({ queryKey: ['api-keys'] }) },
    onError: (e) => toast.error('Revoke failed', errorMessage(e)),
  })

  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (form.name.trim().length < 2) return toast.error('Give the key a descriptive name')
    create.mutate()
  }
  const copy = async () => {
    if (!created) return
    try {
      await navigator.clipboard.writeText(created.key)
      setCopied(true)
    } catch {
      toast.error('Copy failed', 'Select the key and copy it manually.')
    }
  }
  const owner = users.data?.items.find((u) => String(u.id) === form.user_id) ?? me

  return (
    <div className="mx-auto max-w-7xl">
      <PageHeader refreshable title="API keys" description="Long-lived keys for integrations. Send them in the X-API-Key header; each key acts as its owner account."
        actions={<Button icon={<Plus className="h-4 w-4" />} onClick={() => setCreating(true)}>Create API key</Button>} />
      <Card>
        <Toolbar>
          <Select value={status} onChange={(e) => { setStatus(e.target.value as typeof status); setPage(1) }} className="sm:w-44" aria-label="Status">
            <option value="active">Not revoked</option><option value="revoked">Revoked</option><option value="all">All keys</option>
          </Select>
          <p className="text-xs text-slate-500 sm:ml-auto">Keys are stored hashed. A lost key can't be recovered, so revoke it and create a new one.</p>
        </Toolbar>
        {list.isLoading ? <SkeletonRows /> : list.isError ? <ErrorState message={errorMessage(list.error)} onRetry={() => list.refetch()} /> : list.data?.items.length ? (
          <>
            <Table head={['Name', 'Key', 'Acts as', 'Access', 'Status', 'Last used', 'Expires', '']}>
              {list.data.items.map((k) => (
                <tr key={k.id}>
                  <Td><p className="font-medium text-slate-900 dark:text-slate-50">{k.name}</p><p className="text-xs text-slate-500">by {k.created_by ?? '—'} · {formatDate(k.created_at)}</p></Td>
                  <Td className="font-mono text-xs">{k.key_preview}</Td>
                  <Td><p className="text-sm">{k.owner?.full_name}</p><p className="text-xs text-slate-500">{k.owner?.role}</p></Td>
                  <Td>{k.scopes.includes('write') ? <Badge tone="amber">read + write</Badge> : <Badge tone="blue">read only</Badge>}</Td>
                  <Td><Badge tone={k.status === 'active' ? 'green' : k.status === 'expired' ? 'amber' : 'red'}>{k.status}</Badge></Td>
                  <Td className="text-xs">{k.last_used_at ? <>{timeAgo(k.last_used_at)}<p className="text-slate-400">{k.last_used_ip}</p></> : 'Never'}</Td>
                  <Td className="text-xs">{k.expires_at ? formatDate(k.expires_at) : 'Never'}</Td>
                  <Td className="text-right">{k.status !== 'revoked' && <Button size="sm" variant="secondary" onClick={() => setRevoke(k)}>Revoke</Button>}</Td>
                </tr>
              ))}
            </Table>
            <Pagination page={list.data.page} pages={list.data.pages} total={list.data.total} onPage={setPage} />
          </>
        ) : <EmptyState icon={<KeyRound className="h-6 w-6" />} title="No API keys yet" description="Create a key to connect a website widget, CRM or script to the API." />}
      </Card>

      <Card className="mt-6 p-5">
        <h3 className="text-sm font-semibold">Using a key</h3>
        <pre className="mt-3 overflow-x-auto rounded-lg bg-slate-900 p-3 text-xs text-slate-100">curl http://localhost:8000/api/v1/orders -H "X-API-Key: csa_…"</pre>
        <ul className="mt-3 list-disc space-y-1 pl-5 text-sm text-slate-600 dark:text-slate-300">
          <li>A key has the same permissions as its owner account. Prefer a dedicated support-agent account over an admin.</li>
          <li><b>Read only</b> keys can only make GET requests; <b>read + write</b> keys can also create tickets, send chat messages, etc.</li>
          <li>For safety, keys can never change passwords, profiles, roles, settings or other API keys. Those need a normal login.</li>
        </ul>
      </Card>

      <Modal open={creating} onClose={() => setCreating(false)} title="Create API key" description="The full key is shown only once, right after you create it."
        footer={<><Button variant="secondary" onClick={() => setCreating(false)}>Cancel</Button><Button onClick={submit} loading={create.isPending}>Create key</Button></>}>
        <form onSubmit={submit} className="space-y-4">
          <Field label="Name" hint="What will use this key? e.g. “Website chat widget”">{(id) => <Input id={id} value={form.name} maxLength={100} onChange={(e) => setForm({ ...form, name: e.target.value })} />}</Field>
          <Field label="Acts as account" hint="The key inherits this account's role and data access">{(id) => (
            <Select id={id} value={form.user_id} onChange={(e) => setForm({ ...form, user_id: e.target.value })}>
              <option value="">Me ({me?.full_name}, {me?.role})</option>
              {users.data?.items.filter((u) => u.id !== me?.id && u.is_active).map((u) => <option key={u.id} value={u.id}>{u.full_name} · {u.role} · {u.email}</option>)}
            </Select>
          )}</Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Access">{(id) => (
              <Select id={id} value={form.access} onChange={(e) => setForm({ ...form, access: e.target.value })}>
                <option value="read">Read only (GET)</option><option value="read_write">Read + write</option>
              </Select>
            )}</Field>
            <Field label="Expires">{(id) => (
              <Select id={id} value={form.expires} onChange={(e) => setForm({ ...form, expires: e.target.value })}>
                {EXPIRY.map((x) => <option key={x.label} value={x.value}>{x.label}</option>)}
              </Select>
            )}</Field>
          </div>
          {owner?.role === 'admin' && (
            <p className="flex gap-2 rounded-lg bg-amber-50 p-3 text-xs text-amber-900 dark:bg-amber-500/10 dark:text-amber-200">
              <AlertTriangle className="h-4 w-4 shrink-0" /> This key will act as an administrator. Consider a support-agent account instead.
            </p>
          )}
        </form>
      </Modal>

      <Modal open={!!created} onClose={() => setCreated(null)} title={`API key created: ${created?.name ?? ''}`}
        description="Copy it now and store it somewhere safe, such as your integration's secret settings. It won't be shown again."
        footer={<Button onClick={() => setCreated(null)} disabled={!copied}>{copied ? 'Done' : 'Copy the key first'}</Button>}>
        <div className="space-y-3">
          <div className="flex items-center gap-2">
            <code data-testid="new-api-key" className="flex-1 break-all rounded-lg bg-slate-100 p-3 font-mono text-xs dark:bg-navy-800">{created?.key}</code>
            <Button variant="secondary" size="icon" onClick={copy} aria-label="Copy API key">{copied ? <Check className="h-4 w-4 text-emerald-500" /> : <Copy className="h-4 w-4" />}</Button>
          </div>
          <p className="text-xs text-slate-500">Acts as {created?.owner?.full_name} · {created?.scopes.join(' + ')} · {created?.expires_at ? `expires ${formatDate(created.expires_at)}` : 'never expires'}</p>
        </div>
      </Modal>

      <ConfirmDialog open={!!revoke} onClose={() => setRevoke(null)} onConfirm={() => revoke && doRevoke.mutate(revoke.id)} loading={doRevoke.isPending} danger
        confirmLabel="Revoke key" title={`Revoke “${revoke?.name ?? ''}”?`}
        description="Anything using this key stops working immediately. This can't be undone; you'd need to create a new key." />
    </div>
  )
}

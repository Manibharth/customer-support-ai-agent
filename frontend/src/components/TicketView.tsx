import { useState } from 'react'
import { Link } from 'react-router'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Bot, Lock, MessageSquare, Send } from 'lucide-react'
import { api, errorMessage } from '../services/api'
import { useAuthStore, isStaff } from '../stores/auth'
import { toast } from '../stores/ui'
import type { Ticket } from '../types/api'
import { cn, formatDate, timeAgo, titleCase } from '../utils/format'
import { Card, CardHeader, Badge, Button, DemoBadge, Select, Skeleton, StatusBadge, Textarea, Avatar } from './ui/primitives'
import { ConfirmDialog, ErrorState } from './ui/overlay'
import { KeyValue } from './ui/data'

/** Ticket detail shared by customers (own tickets) and staff (all tickets, internal notes, assignment). */
export function TicketView({ id }: { id: number }) {
  const user = useAuthStore((s) => s.user)
  const staff = isStaff(user)
  const qc = useQueryClient()
  const [body, setBody] = useState('')
  const [internal, setInternal] = useState(false)
  const [confirmClose, setConfirmClose] = useState(false)
  const t = useQuery({ queryKey: ['ticket', id], queryFn: () => api<Ticket>(`/tickets/${id}`) })
  const staffList = useQuery({ queryKey: ['staff'], queryFn: () => api<{ id: number; full_name: string; open_tickets: number }[]>('/admin/staff'), enabled: staff })

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ['ticket', id] })
    qc.invalidateQueries({ queryKey: ['tickets'] })
    qc.invalidateQueries({ queryKey: ['inbox'] })
  }
  const comment = useMutation({
    mutationFn: () => api(`/tickets/${id}/comments`, { method: 'POST', body: { body, is_internal: internal } }),
    onSuccess: () => { setBody(''); refresh(); toast.success(internal ? 'Internal note added' : 'Reply sent') },
    onError: (e) => toast.error('Could not send reply', errorMessage(e)),
  })
  const update = useMutation({
    mutationFn: (changes: Record<string, string | boolean>) => api(`/tickets/${id}`, { method: 'PATCH', body: changes }),
    onSuccess: () => { refresh(); toast.success('Ticket updated') },
    onError: (e) => toast.error('Update failed', errorMessage(e)),
  })
  const assign = useMutation({
    mutationFn: (assignee_id: number | null) => api(`/tickets/${id}/assign`, { method: 'POST', body: { assignee_id } }),
    onSuccess: () => { refresh(); toast.success('Assignment updated') },
    onError: (e) => toast.error('Assignment failed', errorMessage(e)),
  })

  if (t.isLoading) return <Card className="space-y-3 p-6"><Skeleton className="h-6 w-1/3" /><Skeleton className="h-4 w-2/3" /><Skeleton className="h-32" /></Card>
  if (t.isError || !t.data) return <Card><ErrorState message={errorMessage(t.error)} onRetry={() => t.refetch()} /></Card>
  const tk = t.data
  const closed = tk.status === 'closed' || tk.status === 'resolved'

  return (
    <div className="grid gap-6 xl:grid-cols-3">
      <div className="space-y-6 xl:col-span-2">
        <Card>
          <div className="space-y-3 p-6">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono text-xs text-slate-500">{tk.ticket_number}</span>
              <StatusBadge value={tk.status} />
              <StatusBadge value={tk.priority} />
              {tk.is_escalated && <Badge tone="red">Escalated</Badge>}
              {tk.is_demo && <DemoBadge />}
            </div>
            <h2 className="text-xl font-semibold">{tk.subject}</h2>
            <p className="whitespace-pre-wrap text-sm leading-6 text-slate-700 dark:text-slate-300">{tk.description}</p>
            {tk.ai_summary && (
              <div className="rounded-lg bg-indigo-50 p-3 text-sm text-indigo-900 ring-1 ring-indigo-100 dark:bg-indigo-500/10 dark:text-indigo-200 dark:ring-indigo-500/20">
                <p className="mb-1 flex items-center gap-1 text-xs font-semibold uppercase tracking-wide"><Bot className="h-3.5 w-3.5" /> AI conversation summary</p>
                {tk.ai_summary}
              </div>
            )}
          </div>
        </Card>

        <Card>
          <CardHeader title="Conversation" description={`${tk.comments?.length ?? 0} replies`} />
          <ul className="divide-y divide-slate-100 dark:divide-navy-800">
            {tk.comments?.length === 0 && <li className="p-6 text-center text-sm text-slate-500">No replies yet. {staff ? 'Reply to the customer below.' : 'Our team will respond here.'}</li>}
            {tk.comments?.map((c) => (
              <li key={c.id} className={cn('flex gap-3 p-5', c.is_internal && 'bg-amber-50/60 dark:bg-amber-500/5')}>
                <Avatar name={c.author?.full_name} />
                <div className="min-w-0 flex-1">
                  <p className="flex flex-wrap items-center gap-2 text-sm">
                    <span className="font-medium">{c.author?.full_name ?? 'System'}</span>
                    {c.author && c.author.role !== 'customer' && <Badge tone="green">Support</Badge>}
                    {c.is_internal && <Badge tone="amber"><Lock className="h-3 w-3" /> Internal note</Badge>}
                    <span className="text-xs text-slate-400">{timeAgo(c.created_at)}</span>
                  </p>
                  <p className="mt-1 whitespace-pre-wrap text-sm text-slate-700 dark:text-slate-300">{c.body}</p>
                </div>
              </li>
            ))}
          </ul>
          <form className="space-y-3 border-t border-slate-100 p-5 dark:border-navy-800" onSubmit={(e) => { e.preventDefault(); if (body.trim()) comment.mutate() }}>
            <Textarea rows={3} value={body} onChange={(e) => setBody(e.target.value)} placeholder={staff ? 'Write a reply to the customer…' : 'Add a reply…'} aria-label="Reply" maxLength={5000} />
            <div className="flex flex-wrap items-center justify-between gap-2">
              {staff ? (
                <label className="flex items-center gap-2 text-sm text-slate-600 dark:text-slate-300">
                  <input type="checkbox" checked={internal} onChange={(e) => setInternal(e.target.checked)} className="h-4 w-4 rounded border-slate-300 text-indigo-700" />
                  Internal note (hidden from customer)
                </label>
              ) : <span />}
              <Button type="submit" loading={comment.isPending} disabled={!body.trim()} icon={<Send className="h-4 w-4" />}>{internal ? 'Add note' : 'Send reply'}</Button>
            </div>
          </form>
        </Card>
      </div>

      <div className="space-y-6">
        <Card className="p-5">
          <KeyValue items={[
            ['Category', titleCase(tk.category)],
            ['Source', titleCase(tk.source)],
            ['Created', formatDate(tk.created_at, true)],
            ['First response', formatDate(tk.first_response_at, true)],
            ['Resolved', formatDate(tk.resolved_at, true)],
            ['Assigned to', tk.assignee?.full_name ?? 'Unassigned'],
            ...(staff && tk.customer ? [['Customer', <Link key="c" className="text-indigo-700 hover:underline dark:text-indigo-300" to={`/admin/customers/${tk.customer.id}`}>{tk.customer.full_name}</Link>] as [string, React.ReactNode]] : []),
            ['Sentiment', tk.sentiment ? <StatusBadge key="s" value={tk.sentiment} /> : '—'],
          ]} />
          {tk.conversation_id && (
            <Link to={staff ? `/admin/conversations/${tk.conversation_id}` : `/app/chat/${tk.conversation_id}`} className="mt-4 inline-flex items-center gap-1.5 text-sm font-medium text-indigo-700 hover:underline dark:text-indigo-300">
              <MessageSquare className="h-4 w-4" /> Open linked conversation
            </Link>
          )}
        </Card>

        {staff ? (
          <Card className="space-y-4 p-5">
            <h3 className="text-sm font-semibold">Manage ticket</h3>
            <label className="block text-sm">
              <span className="mb-1 block text-xs font-medium text-slate-500">Status</span>
              <Select value={tk.status} onChange={(e) => update.mutate({ status: e.target.value })} disabled={update.isPending}>
                {['open', 'in_progress', 'pending', 'resolved', 'closed'].map((s) => <option key={s} value={s}>{titleCase(s)}</option>)}
              </Select>
            </label>
            <label className="block text-sm">
              <span className="mb-1 block text-xs font-medium text-slate-500">Priority</span>
              <Select value={tk.priority} onChange={(e) => update.mutate({ priority: e.target.value })} disabled={update.isPending}>
                {['low', 'medium', 'high', 'urgent'].map((s) => <option key={s} value={s}>{titleCase(s)}</option>)}
              </Select>
            </label>
            <label className="block text-sm">
              <span className="mb-1 block text-xs font-medium text-slate-500">Assignee</span>
              <Select value={tk.assignee?.id ?? ''} onChange={(e) => assign.mutate(e.target.value ? Number(e.target.value) : null)} disabled={assign.isPending}>
                <option value="">Unassigned</option>
                {staffList.data?.map((s) => <option key={s.id} value={s.id}>{s.full_name} ({s.open_tickets} open)</option>)}
              </Select>
            </label>
            <div className="flex gap-2">
              <Button className="flex-1" onClick={() => update.mutate({ status: 'resolved' })} disabled={tk.status === 'resolved'} loading={update.isPending}>Mark resolved</Button>
              {user && tk.assignee?.id !== user.id && <Button variant="secondary" onClick={() => assign.mutate(user.id)} loading={assign.isPending}>Assign to me</Button>}
            </div>
            <div className="flex gap-2">
              <Button variant={tk.is_escalated ? 'secondary' : 'outline'} className="flex-1" loading={update.isPending}
                onClick={() => update.mutate({ is_escalated: !tk.is_escalated })}>
                {tk.is_escalated ? 'Remove escalation' : 'Escalate (high priority)'}
              </Button>
              {closed && <Button variant="secondary" onClick={() => update.mutate({ status: 'open' })} loading={update.isPending}>Reopen</Button>}
            </div>
            {tk.assignments && tk.assignments.length > 0 && (
              <div>
                <p className="mb-1 text-xs font-medium text-slate-500">Assignment history</p>
                <ul className="space-y-1 text-xs text-slate-500">
                  {tk.assignments.map((a, i) => <li key={i}>{formatDate(a.created_at, true)} · {a.assigned_to ?? 'Unassigned'} <span className="text-slate-400">by {a.assigned_by}</span></li>)}
                </ul>
              </div>
            )}
          </Card>
        ) : (
          <Card className="p-5">
            <h3 className="text-sm font-semibold">Need anything else?</h3>
            <p className="mt-1 text-sm text-slate-500">{closed ? 'Reopen this ticket if the problem came back.' : 'Close the ticket once your issue is solved.'}</p>
            <Button className="mt-4 w-full" variant={closed ? 'primary' : 'secondary'} onClick={() => (closed ? update.mutate({ status: 'open' }) : setConfirmClose(true))} loading={update.isPending}>
              {closed ? 'Reopen ticket' : 'Close ticket'}
            </Button>
          </Card>
        )}
      </div>
      <ConfirmDialog open={confirmClose} onClose={() => setConfirmClose(false)} onConfirm={() => { setConfirmClose(false); update.mutate({ status: 'closed' }) }}
        title="Close this ticket?" description="You can reopen it later if the issue comes back." confirmLabel="Close ticket" />
    </div>
  )
}

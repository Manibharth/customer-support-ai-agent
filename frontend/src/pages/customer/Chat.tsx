import { useEffect, useMemo, useRef, useState } from 'react'
import { useLocation, useNavigate, useParams } from 'react-router'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Download, Eraser, Headset, MessageSquarePlus, MoreHorizontal, PanelLeft, Pencil, Sparkles, Trash2 } from 'lucide-react'
import { ChatMessageItem } from '../../components/chat/ChatMessage'
import { Composer } from '../../components/chat/Composer'
import { SearchInput } from '../../components/ui/data'
import { ConfirmDialog, ErrorState, Modal } from '../../components/ui/overlay'
import { Menu } from '../../components/ui/menu'
import { Badge, Button, Field, Input, Skeleton, StatusBadge, Textarea } from '../../components/ui/primitives'
import { useDebounce } from '../../hooks/useDebounce'
import { api, downloadFile, errorMessage } from '../../services/api'
import { streamPost } from '../../services/sse'
import { toast } from '../../stores/ui'
import { useAuthStore } from '../../stores/auth'
import type { Attachment, ChatAction, ChatMessage, Conversation, Page } from '../../types/api'
import { cn, timeAgo } from '../../utils/format'

export const SUGGESTIONS = [
  'Where is my order?',
  'What is your return policy?',
  'My payment failed',
  'How do I reset my password?',
  'I want a refund',
  "My headphones won't pair over Bluetooth",
]

function ConversationList({ activeId, onPick, onNew }: { activeId?: number; onPick: (id: number) => void; onNew: () => void }) {
  const [q, setQ] = useState('')
  const dq = useDebounce(q, 300)
  const { data, isLoading } = useQuery({
    queryKey: ['conversations', { q: dq }],
    queryFn: () => api<Page<Conversation>>('/conversations', { query: { q: dq, page_size: 50 } }),
  })
  return (
    <div className="flex h-full flex-col">
      <div className="space-y-2 border-b border-slate-100 p-3 dark:border-navy-800">
        <Button className="w-full" onClick={onNew} icon={<MessageSquarePlus className="h-4 w-4" />}>New conversation</Button>
        <SearchInput value={q} onChange={setQ} placeholder="Search conversations" />
      </div>
      <ul className="flex-1 space-y-0.5 overflow-y-auto p-2">
        {isLoading && Array.from({ length: 5 }).map((_, i) => <li key={i} className="p-2"><Skeleton className="h-10" /></li>)}
        {data?.items.length === 0 && <li className="p-4 text-center text-sm text-slate-500">{dq ? 'No matches.' : 'No conversations yet.'}</li>}
        {data?.items.map((c) => (
          <li key={c.id}>
            <button onClick={() => onPick(c.id)} className={cn('w-full rounded-lg px-3 py-2 text-left transition', c.id === activeId ? 'bg-indigo-50 dark:bg-indigo-500/10' : 'hover:bg-slate-50 dark:hover:bg-navy-800')}>
              <p className={cn('truncate text-sm', c.id === activeId ? 'font-semibold text-indigo-700 dark:text-indigo-300' : 'font-medium')}>{c.title}</p>
              <p className="mt-0.5 flex items-center gap-1.5 text-[11px] text-slate-400">
                {timeAgo(c.last_message_at ?? c.created_at)}
                {c.status === 'escalated' && <Badge tone="red" className="py-0 text-[10px]">with human</Badge>}
              </p>
            </button>
          </li>
        ))}
      </ul>
    </div>
  )
}

export default function Chat() {
  const params = useParams()
  const routeId = params.id ? Number(params.id) : undefined
  const navigate = useNavigate()
  const qc = useQueryClient()
  const user = useAuthStore((s) => s.user)
  const [live, setLive] = useState<ChatMessage[]>([])
  const [streaming, setStreaming] = useState(false)
  const [stage, setStage] = useState<string | null>(null)
  const [regenerating, setRegenerating] = useState(false)
  const [feedback, setFeedback] = useState<Record<number, boolean>>({})
  const [showList, setShowList] = useState(false)
  const [refundAction, setRefundAction] = useState<ChatAction | null>(null)
  const [refundReason, setRefundReason] = useState('')
  const bottom = useRef<HTMLDivElement>(null)
  const activeId = useRef<number | undefined>(routeId)
  activeId.current = routeId

  const conv = useQuery({
    queryKey: ['conversation', routeId],
    queryFn: () => api<Conversation>(`/conversations/${routeId}`),
    enabled: !!routeId,
    refetchInterval: (q) => (q.state.data?.status === 'escalated' && !streaming ? 8000 : false),
  })

  // Clear in-flight messages only when the user switches conversations, never mid-stream
  // (a ref avoids stale state when StrictMode re-runs effects).
  const streamingRef = useRef(false)
  useEffect(() => {
    if (!streamingRef.current) setLive([])
  }, [routeId])

  const serverMessages = useMemo(() => {
    let msgs = conv.data?.messages ?? []
    if (regenerating) {
      const lastUser = [...msgs].reverse().find((m) => m.role === 'user')
      msgs = msgs.filter((m) => !(lastUser && m.id > lastUser.id && m.role === 'assistant'))
    }
    return msgs
  }, [conv.data, regenerating])
  const messages = useMemo(() => {
    const ids = new Set(serverMessages.map((m) => m.id))
    return [...serverMessages, ...live.filter((m) => !ids.has(m.id))]
  }, [serverMessages, live])

  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [messages.length, live])

  const run = async (body: { message: string; conversation_id?: number; attachment_ids?: number[]; regenerate?: boolean }, optimistic?: ChatMessage) => {
    const placeholder: ChatMessage = { id: -2, conversation_id: body.conversation_id ?? 0, role: 'assistant', content: '', citations: [], actions: [], meta: {}, attachments: [], created_at: null, pending: true }
    streamingRef.current = true
    setLive(optimistic ? [optimistic, placeholder] : [placeholder])
    setStreaming(true)
    setStage(null)
    let convId = body.conversation_id
    streamConvId.current = convId ?? null
    try {
      await streamPost('/chat/stream', body, (e) => {
        const d = e.data as Record<string, unknown>
        if (e.event === 'meta') {
          convId = d.conversation_id as number
          streamConvId.current = convId
          const realId = d.user_message_id as number
          // Swap the optimistic id for the real one so the server copy de-duplicates it.
          setLive((xs) => xs.map((m) => (m.id === -1 ? { ...m, id: realId, conversation_id: convId!, pending: false } : m)))
          if (!activeId.current) navigate(`/app/chat/${convId}`, { replace: true })
          qc.invalidateQueries({ queryKey: ['conversations'] })
        } else if (e.event === 'status') {
          setStage(d.stage as string)
        } else if (e.event === 'token') {
          setLive((xs) => xs.map((m) => (m.id === -2 ? { ...m, content: m.content + (d.text as string) } : m)))
        } else if (e.event === 'replace') {
          setLive((xs) => xs.map((m) => (m.id === -2 ? { ...m, content: d.text as string } : m)))
        } else if (e.event === 'done') {
          const final = d.message as ChatMessage
          setLive((xs) => xs.map((m) => (m.id === -2 ? final : m)))
        } else if (e.event === 'error') {
          toast.error('The assistant ran into a problem', d.message as string)
        }
      })
    } catch (err) {
      toast.error('Message failed', errorMessage(err))
      setLive((xs) => xs.filter((m) => m.id !== -2))
    } finally {
      if (convId) await qc.invalidateQueries({ queryKey: ['conversation', convId] })
      qc.invalidateQueries({ queryKey: ['conversations'] })
      qc.invalidateQueries({ queryKey: ['notifications'] })
      streamingRef.current = false
      setStreaming(false)
      setRegenerating(false)
      setStage(null)
      setLive([])
    }
  }

  const send = (text: string, atts: Attachment[] = []) => {
    if (streaming) return
    const optimistic: ChatMessage = { id: -1, conversation_id: routeId ?? 0, role: 'user', content: text || `Attached: ${atts.map((a) => a.filename).join(', ')}`, citations: [], actions: [], meta: {}, attachments: atts, created_at: null, pending: true }
    run({ message: text, conversation_id: routeId, attachment_ids: atts.map((a) => a.id) }, optimistic)
  }

  const regenerate = () => {
    if (!routeId || streaming) return
    setRegenerating(true)
    run({ message: '', conversation_id: routeId, regenerate: true })
  }

  // --- Stop / rename / download / clear / delete ---------------------------------------------------
  const streamConvId = useRef<number | null>(null)
  const [stopping, setStopping] = useState(false)
  const stop = async () => {
    const id = streamConvId.current ?? routeId
    if (!id) return
    setStopping(true)
    try {
      await api('/chat/stop', { method: 'POST', body: { conversation_id: id } })
    } catch (err) {
      toast.error('Could not stop the response', errorMessage(err))
    } finally {
      setStopping(false)
    }
  }
  const [renaming, setRenaming] = useState(false)
  const [newTitle, setNewTitle] = useState('')
  const [confirmAction, setConfirmAction] = useState<'clear' | 'delete' | null>(null)
  const rename = useMutation({
    mutationFn: () => api(`/conversations/${routeId}`, { method: 'PATCH', body: { title: newTitle } }),
    onSuccess: () => { toast.success('Conversation renamed'); setRenaming(false); qc.invalidateQueries({ queryKey: ['conversation', routeId] }); qc.invalidateQueries({ queryKey: ['conversations'] }) },
    onError: (e) => toast.error('Rename failed', errorMessage(e)),
  })
  const destructive = useMutation({
    mutationFn: (kind: 'clear' | 'delete') => kind === 'clear'
      ? api(`/conversations/${routeId}/messages`, { method: 'DELETE', query: { confirm: true } })
      : api(`/conversations/${routeId}`, { method: 'DELETE', query: { confirm: true } }),
    onSuccess: (_d, kind) => {
      setConfirmAction(null)
      qc.invalidateQueries({ queryKey: ['conversations'] })
      if (kind === 'delete') { toast.success('Conversation deleted'); navigate('/app/chat') }
      else { toast.success('Messages cleared'); qc.invalidateQueries({ queryKey: ['conversation', routeId] }) }
    },
    onError: (e) => toast.error('Action failed', errorMessage(e)),
  })
  const download = async (format: 'md' | 'txt' | 'json') => {
    try {
      await downloadFile(`/conversations/${routeId}/export`, { format }, `conversation.${format}`)
    } catch (err) {
      toast.error('Download failed', errorMessage(err))
    }
  }

  const escalate = useMutation({
    mutationFn: () => api<{ escalation: { ticket_number: string } }>('/chat/escalate', { method: 'POST', body: { conversation_id: routeId } }),
    onSuccess: (d) => {
      toast.success('A human agent will join shortly', `Ticket ${d.escalation.ticket_number} created`)
      qc.invalidateQueries({ queryKey: ['conversation', routeId] })
      qc.invalidateQueries({ queryKey: ['conversations'] })
    },
    onError: (err) => toast.error('Could not reach a human agent', errorMessage(err)),
  })

  const rate = async (messageId: number, helpful: boolean) => {
    setFeedback((f) => ({ ...f, [messageId]: helpful }))
    try {
      await api('/chat/feedback', { method: 'POST', body: { message_id: messageId, helpful } })
      toast.success('Thanks for the feedback')
    } catch (err) {
      toast.error('Feedback not saved', errorMessage(err))
    }
  }

  const onAction = (a: ChatAction) => {
    if (a.type === 'link' && a.href) navigate(a.href)
    else if (a.type === 'request_human') {
      if (routeId) escalate.mutate()
    } else if (a.type === 'create_ticket') navigate(`/app/tickets/new${routeId ? `?conversation=${routeId}` : ''}`)
    else if (a.type === 'confirm_refund') {
      setRefundReason('')
      setRefundAction(a)
    }
  }

  const confirmRefund = () => {
    if (!refundAction?.order_number) return
    const reason = refundReason.trim()
    setRefundAction(null)
    send(`Confirm refund ${refundAction.order_number}${reason ? `. Reason: ${reason}` : ''}`)
  }

  // Suggested questions on the dashboard open the chat with a prefilled question.
  const location = useLocation()
  const prefillSent = useRef(false)
  useEffect(() => {
    const prefill = (location.state as { prefill?: string } | null)?.prefill
    if (prefill && !routeId && !prefillSent.current) {
      prefillSent.current = true
      navigate('/app/chat', { replace: true, state: null })
      send(prefill)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [location.state])

  const lastAssistantId = [...messages].reverse().find((m) => m.role === 'assistant' && m.id > 0)?.id
  const c = conv.data

  return (
    <div className="-mx-4 -my-6 flex h-[calc(100vh-4rem)] lg:-mx-8">
      <aside className={cn('w-72 shrink-0 border-r border-slate-200 bg-white dark:border-navy-800 dark:bg-navy-900', showList ? 'absolute inset-y-16 left-0 z-20 lg:static' : 'hidden lg:block')}>
        <ConversationList activeId={routeId} onPick={(id) => { setShowList(false); navigate(`/app/chat/${id}`) }} onNew={() => { setShowList(false); navigate('/app/chat') }} />
      </aside>
      <section className="flex min-w-0 flex-1 flex-col">
        <div className="flex h-14 items-center gap-3 border-b border-slate-200 bg-white px-4 dark:border-navy-800 dark:bg-navy-900">
          <button className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 lg:hidden dark:hover:bg-navy-800" onClick={() => setShowList((s) => !s)} aria-label="Toggle conversation list">
            <PanelLeft className="h-5 w-5" />
          </button>
          <div className="min-w-0 flex-1">
            <h1 className="truncate text-sm font-semibold">{c?.title ?? 'New conversation'}</h1>
            <p className="text-[11px] text-slate-500">{c ? <>Conversation #{c.id}</> : 'AI assistant · answers from your account and our help center'}</p>
          </div>
          {c && <StatusBadge value={c.status} />}
          {c && (
            <Menu label="Conversation actions" trigger={<MoreHorizontal className="h-5 w-5" />} items={[
              { label: 'Rename', icon: <Pencil className="h-4 w-4" />, onSelect: () => { setNewTitle(c.title); setRenaming(true) }, disabled: streaming },
              { label: 'Download (.md)', icon: <Download className="h-4 w-4" />, onSelect: () => download('md') },
              { label: 'Download (.txt)', icon: <Download className="h-4 w-4" />, onSelect: () => download('txt') },
              { label: 'Download (.json)', icon: <Download className="h-4 w-4" />, onSelect: () => download('json') },
              { label: 'Clear messages', icon: <Eraser className="h-4 w-4" />, onSelect: () => setConfirmAction('clear'), disabled: streaming },
              { label: 'Delete conversation', icon: <Trash2 className="h-4 w-4" />, onSelect: () => setConfirmAction('delete'), danger: true, disabled: streaming },
            ]} />
          )}
          <Button variant="secondary" size="sm" icon={<Headset className="h-4 w-4" />} disabled={!routeId || c?.status === 'escalated' || escalate.isPending} loading={escalate.isPending} onClick={() => escalate.mutate()}>
            <span className="hidden sm:inline">{c?.status === 'escalated' ? 'Human requested' : 'Talk to a human'}</span>
          </Button>
        </div>

        <div className="flex-1 overflow-y-auto bg-slate-50 px-4 py-6 dark:bg-navy-950">
          <div className="mx-auto max-w-3xl space-y-5">
            {conv.isError && <ErrorState message={errorMessage(conv.error)} onRetry={() => conv.refetch()} />}
            {routeId && conv.isLoading && <div className="space-y-4"><Skeleton className="ml-auto h-10 w-1/2" /><Skeleton className="h-24 w-3/4" /></div>}
            {!routeId && messages.length === 0 && (
              <div className="flex flex-col items-center pt-10 text-center">
                <span className="accent-glow flex h-14 w-14 items-center justify-center rounded-2xl bg-navy-900 text-indigo-300 shadow-lg dark:bg-navy-800"><Sparkles className="h-7 w-7" /></span>
                <h2 className="mt-4 text-xl font-semibold">Hi {user?.full_name.split(' ')[0]}, how can we help?</h2>
                <p className="mt-1 max-w-md text-sm text-slate-500">I can check your orders and invoices, explain refund eligibility, troubleshoot products and answer policy questions — or bring in a human.</p>
                <div className="mt-6 grid w-full max-w-xl gap-2 sm:grid-cols-2">
                  {SUGGESTIONS.map((s) => (
                    <button key={s} onClick={() => send(s)} className="rounded-xl bg-white px-4 py-3 text-left text-sm shadow-sm ring-1 ring-slate-200 transition hover:-translate-y-0.5 hover:ring-indigo-300 dark:bg-navy-900 dark:ring-navy-700">{s}</button>
                  ))}
                </div>
              </div>
            )}
            {messages.map((m) => (
              <ChatMessageItem key={`${m.id}-${m.role}`} msg={m} streaming={m.id === -2 && streaming} stage={stage}
                isLastAssistant={m.id === lastAssistantId && !streaming && c?.status !== 'escalated'}
                feedback={feedback[m.id] ?? null} onFeedback={m.role === 'assistant' ? (h) => rate(m.id, h) : undefined}
                onRegenerate={regenerate} onAction={onAction} actionsDisabled={streaming} />
            ))}
            {c?.status === 'escalated' && !streaming && (
              <p className="flex items-center justify-center gap-2 text-xs text-slate-500"><Headset className="h-3.5 w-3.5" /> A human agent has been requested — replies appear here automatically.</p>
            )}
            <div ref={bottom} />
          </div>
        </div>

        <div className="border-t border-slate-200 bg-white p-3 dark:border-navy-800 dark:bg-navy-900">
          <div className="mx-auto max-w-3xl">
            {routeId && messages.length > 0 && messages.length < 3 && !streaming && (
              <div className="mb-2 flex gap-2 overflow-x-auto pb-1">
                {SUGGESTIONS.slice(0, 4).map((s) => <button key={s} onClick={() => send(s)} className="shrink-0 rounded-full bg-slate-100 px-3 py-1 text-xs text-slate-600 hover:bg-indigo-50 hover:text-indigo-700 dark:bg-navy-800 dark:text-slate-300">{s}</button>)}
              </div>
            )}
            <Composer onSend={send} disabled={streaming} onStop={streaming ? stop : undefined} stopping={stopping} />
          </div>
        </div>
      </section>

      <Modal open={renaming} onClose={() => setRenaming(false)} title="Rename conversation" size="sm"
        footer={<><Button variant="secondary" onClick={() => setRenaming(false)}>Cancel</Button><Button onClick={() => newTitle.trim() && rename.mutate()} loading={rename.isPending} disabled={!newTitle.trim()}>Save</Button></>}>
        <form onSubmit={(e) => { e.preventDefault(); if (newTitle.trim()) rename.mutate() }}>
          <Field label="Title">{(id) => <Input id={id} value={newTitle} maxLength={200} onChange={(e) => setNewTitle(e.target.value)} />}</Field>
        </form>
      </Modal>
      <ConfirmDialog open={!!confirmAction} onClose={() => setConfirmAction(null)} danger loading={destructive.isPending}
        onConfirm={() => confirmAction && destructive.mutate(confirmAction)}
        confirmLabel={confirmAction === 'delete' ? 'Delete permanently' : 'Clear messages'}
        title={confirmAction === 'delete' ? 'Delete this conversation?' : 'Clear all messages?'}
        description={confirmAction === 'delete' ? 'The conversation and all its messages will be permanently deleted. This cannot be undone.' : 'Every message in this conversation will be permanently removed. The conversation itself stays. This cannot be undone.'} />
      <ConfirmDialog open={!!refundAction} onClose={() => setRefundAction(null)} onConfirm={confirmRefund}
        title={`Submit refund request for ${refundAction?.order_number ?? ''}?`}
        description="This creates a refund request for our team to review. No money moves until a staff member approves it (and never in this demo)."
        confirmLabel="Yes, submit request">
        <Field label="Reason (optional)">{(id) => <Textarea id={id} rows={3} value={refundReason} onChange={(e) => setRefundReason(e.target.value)} maxLength={300} placeholder="e.g. Item arrived damaged" />}</Field>
      </ConfirmDialog>
    </div>
  )
}

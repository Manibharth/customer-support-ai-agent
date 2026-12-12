import { useState } from 'react'
import { Link } from 'react-router'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Download, MessageSquare, Pencil, Trash2 } from 'lucide-react'
import { PageHeader, Pagination, SearchInput, Table, Td, Toolbar } from '../../components/ui/data'
import { ConfirmDialog, EmptyState, ErrorState, Modal, useConfirm } from '../../components/ui/overlay'
import { Button, Card, Field, Input, Select, SkeletonRows, StatusBadge, ButtonLink } from '../../components/ui/primitives'
import { useDebounce } from '../../hooks/useDebounce'
import { api, downloadFile, errorMessage } from '../../services/api'
import { toast } from '../../stores/ui'
import type { Conversation, Page } from '../../types/api'
import { formatDate, timeAgo, titleCase } from '../../utils/format'

export default function Conversations() {
  const [q, setQ] = useState('')
  const [status, setStatus] = useState('')
  const [page, setPage] = useState(1)
  const dq = useDebounce(q)
  const qc = useQueryClient()
  const del = useConfirm<Conversation>()
  const list = useQuery({
    queryKey: ['conversations', 'history', { dq, status, page }],
    queryFn: () => api<Page<Conversation>>('/conversations', { query: { q: dq, status, page, page_size: 15 } }),
  })
  const [renameTarget, setRenameTarget] = useState<Conversation | null>(null)
  const [title, setTitle] = useState('')
  const rename = useMutation({
    mutationFn: () => api(`/conversations/${renameTarget!.id}`, { method: 'PATCH', body: { title } }),
    onSuccess: () => { toast.success('Conversation renamed'); setRenameTarget(null); qc.invalidateQueries({ queryKey: ['conversations'] }) },
    onError: (e) => toast.error('Rename failed', errorMessage(e)),
  })
  const download = async (c: Conversation) => {
    try {
      await downloadFile(`/conversations/${c.id}/export`, { format: 'md' }, `conversation-${c.id}.md`)
    } catch (err) {
      toast.error('Download failed', errorMessage(err))
    }
  }
  const remove = useMutation({
    mutationFn: (id: number) => api(`/conversations/${id}`, { method: 'DELETE', query: { confirm: true } }),
    onSuccess: () => { toast.success('Conversation deleted'); qc.invalidateQueries({ queryKey: ['conversations'] }); del.close() },
    onError: (e) => toast.error('Delete failed', errorMessage(e)),
  })
  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader refreshable title="Conversation history" description="Search and revisit every conversation with the assistant and our team." actions={<ButtonLink to="/app/chat" icon={<MessageSquare className="h-4 w-4" />}>New conversation</ButtonLink>} />
      <Card>
        <Toolbar>
          <SearchInput value={q} onChange={(v) => { setQ(v); setPage(1) }} placeholder="Search titles and messages" className="sm:w-80" />
          <Select value={status} onChange={(e) => { setStatus(e.target.value); setPage(1) }} className="sm:w-44" aria-label="Filter by status">
            <option value="">All statuses</option>
            {['active', 'escalated', 'resolved'].map((s) => <option key={s} value={s}>{titleCase(s)}</option>)}
          </Select>
        </Toolbar>
        {list.isLoading ? <SkeletonRows /> : list.isError ? <ErrorState message={errorMessage(list.error)} onRetry={() => list.refetch()} /> : list.data?.items.length ? (
          <>
            <Table head={['Conversation', 'Status', 'Messages', 'Last activity', 'Started', '']}>
              {list.data.items.map((c) => (
                <tr key={c.id} className="hover:bg-slate-50 dark:hover:bg-navy-800/40">
                  <Td><Link to={`/app/chat/${c.id}`} className="font-medium text-slate-900 hover:text-indigo-700 dark:text-slate-50">{c.title}</Link>{c.last_intent && <p className="text-xs text-slate-500">Topic: {titleCase(c.last_intent)}</p>}</Td>
                  <Td><StatusBadge value={c.status} /></Td>
                  <Td>{c.message_count}</Td>
                  <Td>{timeAgo(c.last_message_at)}</Td>
                  <Td>{formatDate(c.created_at)}</Td>
                  <Td className="text-right">
                    <span className="inline-flex gap-1">
                      <Button variant="ghost" size="icon" onClick={() => { setTitle(c.title); setRenameTarget(c) }} aria-label={`Rename ${c.title}`} title="Rename"><Pencil className="h-4 w-4" /></Button>
                      <Button variant="ghost" size="icon" onClick={() => download(c)} aria-label={`Download ${c.title}`} title="Download (.md)"><Download className="h-4 w-4" /></Button>
                      <Button variant="ghost" size="icon" onClick={() => del.ask(c)} aria-label={`Delete ${c.title}`} title="Delete"><Trash2 className="h-4 w-4" /></Button>
                    </span>
                  </Td>
                </tr>
              ))}
            </Table>
            <Pagination page={list.data.page} pages={list.data.pages} total={list.data.total} onPage={setPage} />
          </>
        ) : <EmptyState icon={<MessageSquare className="h-6 w-6" />} title={dq ? 'No matching conversations' : 'No conversations yet'} description="Start a chat with the assistant to see it here." />}
      </Card>
      <Modal open={!!renameTarget} onClose={() => setRenameTarget(null)} title="Rename conversation" size="sm"
        footer={<><Button variant="secondary" onClick={() => setRenameTarget(null)}>Cancel</Button><Button onClick={() => title.trim() && rename.mutate()} loading={rename.isPending} disabled={!title.trim()}>Save</Button></>}>
        <form onSubmit={(e) => { e.preventDefault(); if (title.trim()) rename.mutate() }}>
          <Field label="Title">{(id) => <Input id={id} value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} />}</Field>
        </form>
      </Modal>
      <ConfirmDialog open={del.open} onClose={del.close} danger loading={remove.isPending} confirmLabel="Delete permanently"
        title="Delete this conversation?" description={`“${del.target?.title ?? ''}” and all its messages will be permanently deleted. This cannot be undone.`}
        onConfirm={() => del.target && remove.mutate(del.target.id)} />
    </div>
  )
}

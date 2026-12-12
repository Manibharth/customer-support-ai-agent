import { useRef, useState, type DragEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { BookOpen, Eye, FilePlus2, Pencil, RefreshCw, Search, Trash2, UploadCloud } from 'lucide-react'
import { PageHeader, Pagination, SearchInput, StatCard, Table, Td, Toolbar } from '../../components/ui/data'
import { ConfirmDialog, EmptyState, ErrorState, Modal } from '../../components/ui/overlay'
import { Badge, Button, Card, CardHeader, Field, Input, Select, SkeletonRows, StatusBadge, Textarea } from '../../components/ui/primitives'
import { useDebounce } from '../../hooks/useDebounce'
import { api, errorMessage } from '../../services/api'
import { useAuthStore } from '../../stores/auth'
import { toast } from '../../stores/ui'
import type { KnowledgeDoc, Page } from '../../types/api'
import { bytes, cn, formatDate } from '../../utils/format'

const ACCEPT = ['pdf', 'txt', 'md', 'markdown', 'csv', 'docx']

export function validateKbFile(f: File): string | null {
  const ext = f.name.split('.').pop()?.toLowerCase() ?? ''
  if (!ACCEPT.includes(ext)) return 'Allowed formats: PDF, TXT, Markdown, CSV, DOCX'
  if (f.size > 10 * 1024 * 1024) return 'Maximum file size is 10 MB'
  if (f.size === 0) return 'File is empty'
  return null
}

export default function Knowledge() {
  const admin = useAuthStore((s) => s.user?.role === 'admin')
  const qc = useQueryClient()
  const [q, setQ] = useState('')
  const [status, setStatus] = useState('')
  const [page, setPage] = useState(1)
  const [drag, setDrag] = useState(false)
  const [category, setCategory] = useState('general')
  const [view, setView] = useState<number | null>(null)
  const [del, setDel] = useState<KnowledgeDoc | null>(null)
  const [testQ, setTestQ] = useState('')
  const fileRef = useRef<HTMLInputElement>(null)
  const dq = useDebounce(q)
  const list = useQuery({
    queryKey: ['kb', 'admin', { dq, status, page }],
    queryFn: () => api<Page<KnowledgeDoc>>('/knowledge/documents', { query: { q: dq, status, page, page_size: 15 } }),
    refetchInterval: (query) => (query.state.data?.items.some((d) => ['pending', 'processing'].includes(d.status)) ? 2500 : false),
  })
  const stats = useQuery({ queryKey: ['kb', 'stats'], queryFn: () => api<{ documents: number; chunks: number; embedded_chunks: number; vectors: number }>('/knowledge/stats') })
  const doc = useQuery({ queryKey: ['kb', 'doc', view], queryFn: () => api<KnowledgeDoc>(`/knowledge/documents/${view}`), enabled: !!view })
  const refresh = () => { qc.invalidateQueries({ queryKey: ['kb'] }) }

  const upload = useMutation({
    mutationFn: async (file: File) => {
      const form = new FormData()
      form.append('file', file)
      form.append('category', category)
      return api<KnowledgeDoc>('/knowledge/upload', { method: 'POST', form })
    },
    onSuccess: (d) => { toast.success(`Uploaded “${d.title}”`, 'Indexing in the background…'); refresh() },
    onError: (e) => toast.error('Upload failed', errorMessage(e)),
  })
  const reindex = useMutation({
    mutationFn: (document_id?: number) => api('/knowledge/reindex', { method: 'POST', body: { document_id: document_id ?? null } }),
    onSuccess: () => { toast.info('Reindex started'); refresh() },
    onError: (e) => toast.error('Reindex failed', errorMessage(e)),
  })
  const remove = useMutation({
    mutationFn: (id: number) => api(`/knowledge/documents/${id}`, { method: 'DELETE', query: { confirm: true } }),
    onSuccess: () => { toast.success('Document deleted'); setDel(null); refresh() },
    onError: (e) => toast.error('Delete failed', errorMessage(e)),
  })
  // Write a new article / edit an existing Markdown or text document in the browser.
  const [writing, setWriting] = useState(false)
  const [article, setArticle] = useState({ title: '', category: 'faq', content: '', is_published: true })
  const createArticle = useMutation({
    mutationFn: () => api<KnowledgeDoc>('/knowledge/articles', { method: 'POST', body: article }),
    onSuccess: (d) => { toast.success(`Article “${d.title}” saved`, 'Indexing in the background…'); setWriting(false); setArticle({ title: '', category: 'faq', content: '', is_published: true }); refresh() },
    onError: (e) => toast.error('Could not save article', errorMessage(e)),
  })
  const [editing, setEditing] = useState<string | null>(null)
  const startEdit = async (id: number) => {
    try {
      const raw = await api<{ content: string }>(`/knowledge/documents/${id}/raw`)
      setEditing(raw.content)
    } catch (err) {
      toast.error('Cannot edit this document', errorMessage(err))
    }
  }
  const saveEdit = useMutation({
    mutationFn: () => api<KnowledgeDoc>(`/knowledge/documents/${view}/content`, { method: 'PUT', body: { content: editing } }),
    onSuccess: () => { toast.success('Document updated', 'Re-indexing in the background…'); setEditing(null); refresh() },
    onError: (e) => toast.error('Could not save changes', errorMessage(e)),
  })

  const publish = useMutation({
    mutationFn: (d: KnowledgeDoc) => api(`/knowledge/documents/${d.id}`, { method: 'PATCH', body: { is_published: !d.is_published } }),
    onSuccess: refresh,
    onError: (e) => toast.error('Update failed', errorMessage(e)),
  })
  const test = useMutation({ mutationFn: (query: string) => api<{ results: { title: string; score: number; snippet: string; chunk_id: number }[]; stats: Record<string, unknown> }>('/knowledge/search', { method: 'POST', body: { query } }) })

  const handleFiles = (files: FileList | null) => {
    Array.from(files ?? []).forEach((f) => {
      const err = validateKbFile(f)
      if (err) toast.error(`${f.name} rejected`, err)
      else upload.mutate(f)
    })
  }
  const onDrop = (e: DragEvent) => { e.preventDefault(); setDrag(false); handleFiles(e.dataTransfer.files) }

  return (
    <div className="mx-auto max-w-7xl">
      <PageHeader refreshable title="Knowledge base" description="Documents are chunked (~700 tokens), embedded locally with nomic-embed-text and stored in ChromaDB."
        actions={admin && <>
          <Button icon={<FilePlus2 className="h-4 w-4" />} onClick={() => setWriting(true)}>New article</Button>
          <Button variant="secondary" icon={<RefreshCw className="h-4 w-4" />} loading={reindex.isPending} onClick={() => reindex.mutate(undefined)}>Reindex all</Button>
        </>} />
      <div className="mb-6 grid gap-4 sm:grid-cols-4">
        <StatCard label="Documents" value={stats.data?.documents ?? '—'} icon={<BookOpen className="h-5 w-5" />} />
        <StatCard label="Chunks" value={stats.data?.chunks ?? '—'} tone="navy" />
        <StatCard label="Embedded" value={stats.data?.embedded_chunks ?? '—'} tone="green" />
        <StatCard label="Vectors in ChromaDB" value={stats.data?.vectors ?? '—'} tone="amber" />
      </div>
      <div className="mb-6 grid gap-6 lg:grid-cols-2">
        {admin && (
          <Card>
            <CardHeader title="Upload documents" description="PDF, TXT, Markdown, CSV or DOCX · max 10 MB · duplicates are detected" />
            <div className="p-5">
              <div onDragOver={(e) => { e.preventDefault(); setDrag(true) }} onDragLeave={() => setDrag(false)} onDrop={onDrop}
                className={cn('flex flex-col items-center justify-center rounded-xl border-2 border-dashed px-6 py-8 text-center transition', drag ? 'border-indigo-500 bg-indigo-50 dark:bg-indigo-500/10' : 'border-slate-300 dark:border-navy-700')}>
                <UploadCloud className="h-8 w-8 text-indigo-500" />
                <p className="mt-2 text-sm font-medium">Drag & drop files here</p>
                <p className="text-xs text-slate-500">Uploaded documents are treated as untrusted data.</p>
                <div className="mt-4 flex flex-wrap items-center justify-center gap-2">
                  <Select value={category} onChange={(e) => setCategory(e.target.value)} className="h-9 w-40" aria-label="Category">
                    {['general', 'faq', 'policy', 'billing', 'shipping', 'product', 'account'].map((c) => <option key={c} value={c}>{c}</option>)}
                  </Select>
                  <Button onClick={() => fileRef.current?.click()} loading={upload.isPending}>Browse files</Button>
                </div>
                <input ref={fileRef} type="file" multiple hidden accept=".pdf,.txt,.md,.markdown,.csv,.docx" onChange={(e) => { handleFiles(e.target.files); e.target.value = '' }} />
              </div>
            </div>
          </Card>
        )}
        <Card className={cn(!admin && 'lg:col-span-2')}>
          <CardHeader title="Retrieval tester" description="Run the same hybrid search the FAQ agent uses" />
          <form className="flex gap-2 p-5" onSubmit={(e) => { e.preventDefault(); if (testQ.trim().length >= 2) test.mutate(testQ.trim()) }}>
            <Input value={testQ} onChange={(e) => setTestQ(e.target.value)} placeholder="e.g. how long do refunds take" aria-label="Test query" />
            <Button type="submit" icon={<Search className="h-4 w-4" />} loading={test.isPending}>Search</Button>
          </form>
          {test.data && (
            <div className="space-y-2 px-5 pb-5">
              <p className="text-xs text-slate-500">mode: {String(test.data.stats.mode)} · semantic candidates {String(test.data.stats.semantic_candidates)} · keyword {String(test.data.stats.keyword_candidates)}</p>
              {test.data.results.length === 0 ? <p className="text-sm text-slate-500">No results above the relevance threshold — the assistant would say it doesn't know.</p> :
                test.data.results.map((r) => (
                  <div key={r.chunk_id} className="rounded-lg p-3 text-sm ring-1 ring-slate-200 dark:ring-navy-700">
                    <p className="flex justify-between font-medium">{r.title}<Badge tone="green">{Math.round(r.score * 100)}%</Badge></p>
                    <p className="mt-1 line-clamp-2 text-xs text-slate-500">{r.snippet}</p>
                  </div>
                ))}
            </div>
          )}
        </Card>
      </div>
      <Card>
        <Toolbar>
          <SearchInput value={q} onChange={(v) => { setQ(v); setPage(1) }} placeholder="Search documents" className="sm:w-72" />
          <Select value={status} onChange={(e) => { setStatus(e.target.value); setPage(1) }} className="sm:w-40" aria-label="Status">
            <option value="">All statuses</option>{['indexed', 'partial', 'processing', 'pending', 'failed'].map((s) => <option key={s} value={s}>{s}</option>)}
          </Select>
        </Toolbar>
        {list.isLoading ? <SkeletonRows /> : list.isError ? <ErrorState message={errorMessage(list.error)} onRetry={() => list.refetch()} /> : list.data?.items.length ? (
          <>
            <Table head={['Document', 'Type', 'Category', 'Chunks', 'Status', 'Published', 'Indexed', '']}>
              {list.data.items.map((d) => (
                <tr key={d.id}>
                  <Td><p className="font-medium text-slate-900 dark:text-slate-50">{d.title}</p><p className="text-xs text-slate-500">{d.filename} · {bytes(d.size_bytes)}</p>{d.error && <p className="mt-1 max-w-sm text-xs text-amber-600">{d.error}</p>}</Td>
                  <Td className="uppercase">{d.file_type}</Td>
                  <Td>{d.category}</Td>
                  <Td>{d.chunk_count}</Td>
                  <Td><StatusBadge value={d.status} /></Td>
                  <Td>
                    {admin ? (
                      <button onClick={() => publish.mutate(d)} className={cn('relative h-5 w-9 rounded-full transition', d.is_published ? 'bg-indigo-600' : 'bg-slate-300 dark:bg-navy-700')} role="switch" aria-checked={d.is_published} aria-label={`Publish ${d.title}`}>
                        <span className={cn('absolute top-0.5 h-4 w-4 rounded-full bg-white transition', d.is_published ? 'left-[18px]' : 'left-0.5')} />
                      </button>
                    ) : d.is_published ? 'Yes' : 'No'}
                  </Td>
                  <Td>{formatDate(d.last_indexed_at, true)}</Td>
                  <Td className="whitespace-nowrap text-right">
                    <Button variant="ghost" size="icon" onClick={() => setView(d.id)} aria-label={`View ${d.title}`}><Eye className="h-4 w-4" /></Button>
                    {admin && <>
                      <Button variant="ghost" size="icon" onClick={() => reindex.mutate(d.id)} aria-label={`Reindex ${d.title}`}><RefreshCw className="h-4 w-4" /></Button>
                      <Button variant="ghost" size="icon" onClick={() => setDel(d)} aria-label={`Delete ${d.title}`}><Trash2 className="h-4 w-4 text-rose-500" /></Button>
                    </>}
                  </Td>
                </tr>
              ))}
            </Table>
            <Pagination page={list.data.page} pages={list.data.pages} total={list.data.total} onPage={setPage} />
          </>
        ) : <EmptyState icon={<BookOpen className="h-6 w-6" />} title="No documents yet" description="Upload policies and guides so the FAQ agent can answer with citations." />}
      </Card>
      <Modal open={writing} onClose={() => setWriting(false)} title="New knowledge article" description="Written in Markdown, indexed for the AI assistant and cited in answers." size="lg"
        footer={<><Button variant="secondary" onClick={() => setWriting(false)}>Cancel</Button>
          <Button onClick={() => createArticle.mutate()} loading={createArticle.isPending} disabled={article.title.trim().length < 3 || article.content.trim().length < 20}>Save & index</Button></>}>
        <div className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-3">
            <div className="sm:col-span-2"><Field label="Title">{(id) => <Input id={id} value={article.title} maxLength={200} onChange={(e) => setArticle({ ...article, title: e.target.value })} />}</Field></div>
            <Field label="Category">{(id) => (
              <Select id={id} value={article.category} onChange={(e) => setArticle({ ...article, category: e.target.value })}>
                {['faq', 'policy', 'billing', 'shipping', 'product', 'account', 'general'].map((c) => <option key={c} value={c}>{c}</option>)}
              </Select>
            )}</Field>
          </div>
          <Field label="Content (Markdown)" hint="At least 20 characters. Use ## headings and numbered steps; the AI cites sections.">
            {(id) => <Textarea id={id} rows={12} className="font-mono text-xs" value={article.content} onChange={(e) => setArticle({ ...article, content: e.target.value })} placeholder={'## How do I…\n\n1. First step\n2. Second step'} />}
          </Field>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={article.is_published} onChange={(e) => setArticle({ ...article, is_published: e.target.checked })} className="h-4 w-4 rounded border-slate-300" />
            Publish to customers (unpublished articles are visible to staff only)
          </label>
        </div>
      </Modal>
      <Modal open={!!view} onClose={() => { setView(null); setEditing(null) }} title={doc.data?.title ?? 'Document'} description={doc.data ? `${doc.data.chunk_count} chunks · ${doc.data.status}` : undefined} size="lg"
        footer={admin && doc.data && ['md', 'txt'].includes(doc.data.file_type) ? (editing === null
          ? <Button variant="secondary" icon={<Pencil className="h-4 w-4" />} onClick={() => view && startEdit(view)}>Edit content</Button>
          : <><Button variant="secondary" onClick={() => setEditing(null)}>Cancel</Button><Button onClick={() => saveEdit.mutate()} loading={saveEdit.isPending} disabled={(editing ?? '').trim().length < 20}>Save & re-index</Button></>) : undefined}>
        {editing !== null ? (
          <Textarea rows={16} className="font-mono text-xs" value={editing} onChange={(e) => setEditing(e.target.value)} aria-label="Document content" />
        ) : (
        <div className="max-h-[60vh] space-y-3 overflow-y-auto">
          {doc.data?.chunks?.map((c) => (
            <div key={c.index} className="rounded-lg p-3 text-sm ring-1 ring-slate-200 dark:ring-navy-700">
              <p className="mb-1 flex flex-wrap gap-2 text-xs text-slate-500">Chunk {c.index + 1}{c.page ? ` · page ${c.page}` : ''}{c.section ? ` · ${c.section}` : ''} · ~{c.token_count} tokens <Badge tone={c.embedded ? 'green' : 'amber'}>{c.embedded ? 'embedded' : 'keyword only'}</Badge></p>
              <p className="whitespace-pre-wrap text-slate-700 dark:text-slate-300">{c.content}</p>
            </div>
          ))}
        </div>
        )}
      </Modal>
      <ConfirmDialog open={!!del} onClose={() => setDel(null)} danger loading={remove.isPending} confirmLabel="Delete document"
        title={`Delete “${del?.title ?? ''}”?`} description="The file, its chunks and its vectors will be permanently removed. The assistant will no longer cite it."
        onConfirm={() => del && remove.mutate(del.id)} />
    </div>
  )
}

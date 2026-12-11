import { useState } from 'react'
import { Link, useParams } from 'react-router'
import { useMutation, useQuery } from '@tanstack/react-query'
import { ArrowLeft, BookOpen, FileText, MessageSquare, Search } from 'lucide-react'
import { Markdown } from '../../components/chat/Markdown'
import { PageHeader } from '../../components/ui/data'
import { EmptyState, ErrorState } from '../../components/ui/overlay'
import { Badge, Button, Card, Input, Skeleton, ButtonLink } from '../../components/ui/primitives'
import { api, errorMessage } from '../../services/api'
import type { KnowledgeDoc, Page } from '../../types/api'
import { formatDate, titleCase } from '../../utils/format'

interface SearchResult { document_id: number; chunk_id: number; title: string; section?: string | null; score: number; snippet: string; content: string }

export default function Help() {
  const [q, setQ] = useState('')
  const docs = useQuery({ queryKey: ['kb', 'public'], queryFn: () => api<Page<KnowledgeDoc>>('/knowledge/documents', { query: { page_size: 50 } }) })
  const search = useMutation({ mutationFn: (query: string) => api<{ results: SearchResult[]; stats: { mode: string } }>('/knowledge/search', { method: 'POST', body: { query } }) })
  return (
    <div className="mx-auto max-w-5xl">
      <PageHeader title="Knowledge base" description="Policies, guides and troubleshooting articles." />
      <Card className="mb-6 overflow-hidden">
        <div className="relative overflow-hidden bg-navy-900 p-8 text-navy-50">
          <div aria-hidden className="pointer-events-none absolute -right-10 -top-24 h-72 w-72 rounded-full blur-2xl" style={{ background: 'radial-gradient(closest-side, color-mix(in oklab, var(--color-indigo-600) 32%, transparent), transparent)' }} />
          <h2 className="text-xl font-semibold">How can we help?</h2>
          <form className="relative mt-4 max-w-xl" onSubmit={(e) => { e.preventDefault(); if (q.trim().length >= 2) search.mutate(q.trim()) }}>
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="e.g. How long does shipping take?" className="h-12 pl-9 pr-28 text-slate-900" aria-label="Search the knowledge base" />
            <Button type="submit" className="absolute right-1.5 top-1.5" loading={search.isPending}>Search</Button>
          </form>
        </div>
        {search.data && (
          <div className="p-5">
            <p className="mb-3 text-xs text-slate-500">{search.data.results.length} result(s) · {search.data.stats.mode} search</p>
            {search.data.results.length === 0 ? (
              <p className="text-sm text-slate-600 dark:text-slate-300">No reliable matches. Try different words or <Link to="/app/chat" className="font-medium text-indigo-700">ask the assistant</Link>.</p>
            ) : (
              <ul className="space-y-3">
                {search.data.results.map((r) => (
                  <li key={r.chunk_id} className="rounded-lg p-3 ring-1 ring-slate-200 dark:ring-navy-700">
                    <Link to={`/app/help/${r.document_id}`} className="font-medium text-indigo-700 hover:underline dark:text-indigo-300">{r.title}{r.section ? ` — ${r.section}` : ''}</Link>
                    <p className="mt-1 line-clamp-3 text-sm text-slate-600 dark:text-slate-300">{r.snippet}</p>
                    <p className="mt-1 text-[11px] text-slate-400">relevance {Math.round(r.score * 100)}%</p>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
        {search.isError && <p className="p-5 text-sm text-rose-600">{errorMessage(search.error)}</p>}
      </Card>
      {docs.isLoading ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">{[1, 2, 3, 4, 5, 6].map((i) => <Skeleton key={i} className="h-28" />)}</div>
      ) : docs.isError ? <Card><ErrorState message={errorMessage(docs.error)} onRetry={() => docs.refetch()} /></Card> : docs.data?.items.length ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {docs.data.items.map((d) => (
            <Link key={d.id} to={`/app/help/${d.id}`} className="group rounded-xl bg-white p-5 shadow-sm ring-1 ring-slate-200 transition hover:-translate-y-0.5 hover:ring-indigo-300 dark:bg-navy-900 dark:ring-navy-800">
              <FileText className="h-5 w-5 text-slate-400" />
              <h3 className="mt-3 font-semibold group-hover:text-indigo-700 dark:group-hover:text-indigo-300">{d.title}</h3>
              <p className="mt-1 text-xs text-slate-500">{titleCase(d.category)} · updated {formatDate(d.last_indexed_at ?? d.created_at)}</p>
            </Link>
          ))}
        </div>
      ) : <Card><EmptyState icon={<BookOpen className="h-6 w-6" />} title="No articles published yet" /></Card>}
    </div>
  )
}

export function HelpArticle() {
  const { id } = useParams()
  const d = useQuery({ queryKey: ['kb', 'doc', id], queryFn: () => api<KnowledgeDoc>(`/knowledge/documents/${id}`) })
  return (
    <div className="mx-auto max-w-3xl">
      <Link to="/app/help" className="mb-4 inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-800 dark:hover:text-slate-50"><ArrowLeft className="h-4 w-4" /> Knowledge base</Link>
      <Card className="p-8">
        {d.isLoading ? <div className="space-y-3"><Skeleton className="h-8 w-2/3" /><Skeleton className="h-4" /><Skeleton className="h-4" /></div> :
          d.isError || !d.data ? <ErrorState message={errorMessage(d.error)} /> : (
            <>
              <div className="mb-6 flex flex-wrap items-center gap-2"><Badge tone="indigo">{titleCase(d.data.category)}</Badge><span className="text-xs text-slate-500">{d.data.file_type.toUpperCase()} · updated {formatDate(d.data.last_indexed_at)}</span></div>
              {d.data.file_type === 'md'
                ? <Markdown className="article">{(d.data.chunks ?? []).map((c) => c.content).join('\n\n')}</Markdown>
                : <div className="article">{(d.data.chunks ?? []).map((c) => <p key={c.index} className="whitespace-pre-wrap">{c.content}</p>)}</div>}
            </>
          )}
      </Card>
      <Card className="mt-6 flex flex-col items-start gap-3 p-5 sm:flex-row sm:items-center sm:justify-between">
        <p className="text-sm text-slate-600 dark:text-slate-300">Still have questions?</p>
        <ButtonLink to="/app/chat" variant="outline" icon={<MessageSquare className="h-4 w-4" />}>Ask the assistant</ButtonLink>
      </Card>
    </div>
  )
}

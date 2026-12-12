import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Activity, Bot, CheckCircle2, Cpu, Lock, ShieldCheck, Wrench, XCircle } from 'lucide-react'
import { SettingsForm } from '../../components/SettingsForm'
import { PageHeader } from '../../components/ui/data'
import { ErrorState } from '../../components/ui/overlay'
import { Badge, Button, Card, CardHeader, Skeleton } from '../../components/ui/primitives'
import { useReady } from '../../components/layout/AIStatusBanner'
import { useSettings } from '../../hooks/useSettings'
import { api, errorMessage } from '../../services/api'
import { useAuthStore } from '../../stores/auth'
import { toast } from '../../stores/ui'
import type { AgentPerf } from '../../types/api'
import { AGENT_LABELS, bytes, cn, ms } from '../../utils/format'

interface AgentsResponse {
  agents: { name: string; description: string; enabled: boolean; locked: boolean; performance: AgentPerf | null }[]
  max_iterations: number
  tools: { name: string; description: string; roles: string[]; mutating: boolean }[]
}

export function Agents() {
  const admin = useAuthStore((s) => s.user?.role === 'admin')
  const q = useQuery({ queryKey: ['ai-agents'], queryFn: () => api<AgentsResponse>('/admin/agents') })
  const { byKey, save } = useSettings()
  const [busy, setBusy] = useState<string | null>(null)
  const toggle = (name: string, enabled: boolean) => {
    const current = (byKey['agents.enabled']?.value ?? {}) as Record<string, boolean>
    setBusy(name)
    save.mutate({ 'agents.enabled': { ...current, [name]: enabled } }, { onSettled: () => setBusy(null) })
  }
  return (
    <div className="mx-auto max-w-7xl">
      <PageHeader eyebrow="AI configuration" title="AI agents" description="LangGraph multi-agent workflow: guard → memory → intent & sentiment → supervisor → specialist → generation → validation." />
      {q.isError && <Card><ErrorState message={errorMessage(q.error)} onRetry={() => q.refetch()} /></Card>}
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {q.isLoading && Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-40" />)}
        {q.data?.agents.map((a) => (
          <Card key={a.name} className={cn('p-5', !a.enabled && 'opacity-70')}>
            <div className="flex items-start justify-between gap-3">
              <div className="flex items-center gap-3">
                <span className="rounded-lg bg-indigo-50 p-2 text-indigo-700 dark:bg-indigo-500/10 dark:text-indigo-300"><Bot className="h-5 w-5" /></span>
                <div>
                  <p className="font-semibold">{AGENT_LABELS[a.name] ?? a.name}</p>
                  <p className="font-mono text-[11px] text-slate-400">{a.name}</p>
                </div>
              </div>
              {a.locked ? <Badge tone="slate"><Lock className="h-3 w-3" /> required</Badge> : (
                <button role="switch" aria-checked={a.enabled} aria-label={`Enable ${a.name} agent`} disabled={!admin || busy === a.name} onClick={() => toggle(a.name, !a.enabled)}
                  className={cn('relative h-6 w-11 shrink-0 rounded-full transition disabled:opacity-50', a.enabled ? 'bg-indigo-600' : 'bg-slate-300 dark:bg-navy-700')}>
                  <span className={cn('absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition', a.enabled ? 'left-[22px]' : 'left-0.5')} />
                </button>
              )}
            </div>
            <p className="mt-3 text-sm text-slate-600 dark:text-slate-300">{a.description}</p>
            <dl className="mt-4 grid grid-cols-3 gap-2 border-t border-slate-100 pt-3 text-center text-xs dark:border-navy-800">
              <div><dt className="text-slate-500">Steps (30d)</dt><dd className="mt-0.5 font-semibold">{a.performance?.steps ?? 0}</dd></div>
              <div><dt className="text-slate-500">Avg latency</dt><dd className="mt-0.5 font-semibold">{ms(a.performance?.avg_latency_ms)}</dd></div>
              <div><dt className="text-slate-500">Success</dt><dd className="mt-0.5 font-semibold">{a.performance ? `${a.performance.success_rate}%` : '—'}</dd></div>
            </dl>
          </Card>
        ))}
      </div>
      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader title="Orchestration limits" description="Protects local resources and prevents routing loops" />
          <div className="p-5"><SettingsForm keys={['agents.max_iterations', 'agents.escalate_on_repeated_frustration', 'ai.llm_intent_fallback', 'ai.context_messages']} /></div>
        </Card>
        <Card>
          <CardHeader title={<span className="flex items-center gap-2"><Wrench className="h-4 w-4" /> Secure tools</span>} description="Typed, authenticated, authorized, time-limited and audited. The model never gets SQL, shell or file access." />
          <ul className="max-h-[26rem] divide-y divide-slate-100 overflow-y-auto dark:divide-navy-800">
            {q.data?.tools.map((t) => (
              <li key={t.name} className="px-5 py-3">
                <p className="flex flex-wrap items-center gap-2 font-mono text-sm">{t.name}{t.mutating && <Badge tone="amber">writes</Badge>}<span className="font-sans text-[11px] text-slate-400">{t.roles.join(', ')}</span></p>
                <p className="mt-0.5 text-xs text-slate-500">{t.description}</p>
              </li>
            ))}
          </ul>
        </Card>
      </div>
    </div>
  )
}

export function Models() {
  const ready = useReady()
  const models = useQuery({ queryKey: ['models'], queryFn: () => api<{ available: boolean; models: { name: string; size: number; parameter_size?: string; quantization?: string; family?: string; capabilities: string[] }[]; chat_model: string; embedding_model: string; error?: string }>('/models') })
  const ai = ready.data?.checks?.ai as Record<string, unknown> | undefined
  const chatModels = (models.data?.models ?? []).filter((m) => !m.capabilities?.includes('embedding') || m.capabilities.includes('completion')).map((m) => m.name)
  const qc = useQueryClient()
  type Probe = { ok: boolean; ms: number; error?: string }
  const test = useMutation({
    mutationFn: () => api<{ ok: boolean; model: string; chat: Probe & { sample?: string }; embeddings: Probe & { dimensions?: number } }>('/admin/ai/test', { method: 'POST' }),
    onSuccess: (d) => {
      qc.invalidateQueries({ queryKey: ['ready'] })
      if (d.ok) toast.success('Local AI is working', `Chat ${ms(d.chat.ms)} · embeddings ${ms(d.embeddings.ms)}`)
      else toast.error('Local AI test failed', d.chat.error ?? d.embeddings.error)
    },
    onError: (e) => toast.error('Test could not run', errorMessage(e)),
  })
  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader eyebrow="AI configuration" title="AI model" description="Local inference through Ollama. No paid or cloud LLM is ever used."
        actions={<Button icon={<Activity className="h-4 w-4" />} loading={test.isPending} onClick={() => test.mutate()}>Test AI connection</Button>} />
      {test.data && (
        <Card className="mb-6 p-5" role="status">
          <p className={cn('flex items-center gap-2 text-sm font-semibold', test.data.ok ? 'text-emerald-600' : 'text-rose-600')}>
            {test.data.ok ? <CheckCircle2 className="h-4 w-4" /> : <XCircle className="h-4 w-4" />}
            {test.data.ok ? `Working: ${test.data.model} answered` : 'Problem found'}
          </p>
          <dl className="mt-3 grid gap-3 text-sm sm:grid-cols-2">
            <div><dt className="text-slate-500">Chat generation</dt><dd>{test.data.chat.ok ? `OK in ${ms(test.data.chat.ms)} · reply “${test.data.chat.sample}”` : test.data.chat.error}</dd></div>
            <div><dt className="text-slate-500">Embeddings</dt><dd>{test.data.embeddings.ok ? `OK in ${ms(test.data.embeddings.ms)} · ${test.data.embeddings.dimensions} dimensions` : test.data.embeddings.error}</dd></div>
          </dl>
        </Card>
      )}
      <div className="mb-6 grid gap-4 md:grid-cols-3">
        <Card className="p-5">
          <p className="flex items-center gap-2 text-sm font-semibold"><Cpu className="h-4 w-4" /> Ollama server</p>
          <p className={cn('mt-2 flex items-center gap-1.5 text-sm', ai?.available ? 'text-emerald-600' : 'text-rose-600')}>
            {ai?.available ? <CheckCircle2 className="h-4 w-4" /> : <XCircle className="h-4 w-4" />}{ai?.available ? 'Reachable' : 'Unreachable'}
          </p>
          <p className="mt-1 font-mono text-xs text-slate-500">{String(ai?.base_url ?? '')}</p>
        </Card>
        <Card className="p-5">
          <p className="text-sm font-semibold">Chat model</p>
          <p className="mt-2 font-mono text-sm">{models.data?.chat_model ?? '—'}</p>
          <Badge tone={ai?.model_available ? 'green' : 'red'} className="mt-2">{ai?.model_available ? 'installed' : 'missing'}</Badge>
        </Card>
        <Card className="p-5">
          <p className="text-sm font-semibold">Embedding model</p>
          <p className="mt-2 font-mono text-sm">{models.data?.embedding_model ?? '—'}</p>
          <Badge tone={ai?.embedding_available ? 'green' : 'red'} className="mt-2">{ai?.embedding_available ? 'installed' : 'missing'}</Badge>
        </Card>
      </div>
      {typeof ai?.error === 'string' && <p className="mb-6 rounded-lg bg-amber-50 p-3 text-sm text-amber-800 dark:bg-amber-500/10 dark:text-amber-200">{ai.error}</p>}
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader title="Generation settings" description="Applied to new messages immediately" />
          <div className="p-5"><SettingsForm keys={['ai.model', 'ai.temperature', 'ai.max_tokens', 'ai.system_persona']} extra={chatModels.length ? { 'ai.model': { options: chatModels } } : undefined} /></div>
        </Card>
        <Card>
          <CardHeader title="Retrieval (RAG) settings" description="Chunking changes apply on the next reindex" />
          <div className="p-5"><SettingsForm keys={['rag.top_k', 'rag.relevance_threshold', 'rag.hybrid_search', 'rag.chunk_size_tokens', 'rag.chunk_overlap_tokens']} /></div>
        </Card>
        <Card className="lg:col-span-2">
          <CardHeader title="Installed models" description="From the local Ollama server" />
          {models.isLoading ? <div className="p-5"><Skeleton className="h-20" /></div> : models.data?.available ? (
            <ul className="divide-y divide-slate-100 dark:divide-navy-800">
              {models.data.models.map((m) => (
                <li key={m.name} className="flex flex-wrap items-center justify-between gap-2 px-5 py-3 text-sm">
                  <span className="font-mono">{m.name}</span>
                  <span className="flex flex-wrap gap-2 text-xs text-slate-500">{m.family} · {m.parameter_size} · {m.quantization ?? 'n/a'} · {bytes(m.size ?? 0)} {m.capabilities.map((c) => <Badge key={c}>{c}</Badge>)}</span>
                </li>
              ))}
            </ul>
          ) : <p className="p-5 text-sm text-rose-600">{models.data?.error ?? 'Ollama unavailable'}</p>}
          <p className="flex items-center gap-1.5 border-t border-slate-100 px-5 py-3 text-xs text-slate-500 dark:border-navy-800"><ShieldCheck className="h-3.5 w-3.5" /> Pull additional models with <code className="rounded bg-slate-100 px-1 dark:bg-navy-800">ollama pull &lt;model&gt;</code>; only installed models can be selected.</p>
        </Card>
      </div>
    </div>
  )
}

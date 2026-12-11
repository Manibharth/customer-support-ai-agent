import { useState } from 'react'
import { BookOpen, Check, ChevronDown, Copy, FileText, Headset, Link2, RefreshCw, RotateCcw, ShieldAlert, Sparkles, ThumbsDown, ThumbsUp, Ticket, UserRound } from 'lucide-react'
import type { ChatAction, ChatMessage as Msg } from '../../types/api'
import { AGENT_LABELS, cn, ms, timeAgo } from '../../utils/format'
import { Badge } from '../ui/primitives'
import { Markdown } from './Markdown'

export function TypingIndicator({ stage }: { stage?: string | null }) {
  return (
    <div className="flex items-center gap-2 text-sm text-slate-500 dark:text-slate-400" role="status" aria-live="polite">
      <span className="flex gap-1">
        <span className="typing-dot h-1.5 w-1.5 rounded-full bg-indigo-500" />
        <span className="typing-dot h-1.5 w-1.5 rounded-full bg-indigo-500" />
        <span className="typing-dot h-1.5 w-1.5 rounded-full bg-indigo-500" />
      </span>
      <span>{stage ? `${stage}…` : 'Thinking…'}</span>
    </div>
  )
}

const ACTION_ICONS = { request_human: Headset, create_ticket: Ticket, confirm_refund: RotateCcw, link: Link2 }

function Citations({ items }: { items: Msg['citations'] }) {
  const [open, setOpen] = useState<number | null>(null)
  if (!items?.length) return null
  return (
    <div className="mt-3 border-t border-slate-100 pt-2.5 dark:border-navy-800">
      <p className="mb-1.5 flex items-center gap-1 text-[11px] font-medium uppercase tracking-wide text-slate-400"><BookOpen className="h-3 w-3" /> Sources</p>
      <div className="flex flex-wrap gap-1.5">
        {items.map((c, i) => (
          <button key={c.chunk_id} onClick={() => setOpen(open === i ? null : i)} aria-expanded={open === i}
            className="inline-flex items-center gap-1 rounded-md bg-slate-100 px-2 py-1 text-xs text-slate-700 hover:bg-indigo-50 hover:text-indigo-700 dark:bg-navy-800 dark:text-slate-300 dark:hover:bg-indigo-500/10">
            <FileText className="h-3 w-3" /> [{i + 1}] {c.title}{c.page ? ` · p.${c.page}` : ''}
            <ChevronDown className={cn('h-3 w-3 transition', open === i && 'rotate-180')} />
          </button>
        ))}
      </div>
      {open !== null && items[open] && (
        <blockquote className="mt-2 animate-fade-in rounded-lg bg-slate-50 p-2.5 text-xs leading-5 text-slate-600 ring-1 ring-slate-200 dark:bg-navy-950/60 dark:text-slate-300 dark:ring-navy-800">
          {items[open].section && <p className="mb-1 font-medium">{items[open].section}</p>}
          {items[open].snippet}…
          <p className="mt-1 text-[10px] text-slate-400">relevance {Math.round(items[open].score * 100)}%</p>
        </blockquote>
      )}
    </div>
  )
}

export function ChatMessageItem({ msg, streaming, stage, isLastAssistant, feedback, onFeedback, onRegenerate, onAction, showMeta, actionsDisabled }: {
  msg: Msg
  streaming?: boolean
  stage?: string | null
  isLastAssistant?: boolean
  feedback?: boolean | null
  onFeedback?: (helpful: boolean) => void
  onRegenerate?: () => void
  onAction?: (a: ChatAction) => void
  showMeta?: boolean
  actionsDisabled?: boolean
}) {
  const [copied, setCopied] = useState(false)
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(msg.content)
      setCopied(true)
      setTimeout(() => setCopied(false), 1500)
    } catch {
      /* clipboard blocked */
    }
  }

  if (msg.role === 'user') {
    return (
      <div className="flex animate-slide-up justify-end">
        <div className="max-w-[85%] sm:max-w-[70%]">
          <div className="whitespace-pre-wrap break-words rounded-2xl rounded-br-md bg-navy-900 px-4 py-2.5 text-[0.94rem] text-navy-50 shadow-sm dark:bg-navy-700">{msg.content}</div>
          {msg.attachments?.length > 0 && (
            <div className="mt-1 flex flex-wrap justify-end gap-1">
              {msg.attachments.map((a) => <Badge key={a.id}><FileText className="h-3 w-3" />{a.filename}</Badge>)}
            </div>
          )}
          <p className="mt-1 text-right text-[11px] text-slate-400">{msg.pending ? 'Sending…' : timeAgo(msg.created_at)}</p>
        </div>
      </div>
    )
  }

  const human = msg.role === 'agent'
  const v = msg.meta?.validation
  return (
    <div className="flex animate-slide-up gap-3">
      <span className={cn('mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-white', human ? 'bg-emerald-600' : 'bg-navy-900 text-indigo-300 dark:bg-navy-700')} aria-hidden>
        {human ? <UserRound className="h-4 w-4" /> : <Sparkles className="h-4 w-4" />}
      </span>
      <div className="min-w-0 max-w-[90%] sm:max-w-[78%]">
        <div className="mb-1 flex flex-wrap items-center gap-1.5 text-xs text-slate-500 dark:text-slate-400">
          <span className="font-medium text-slate-700 dark:text-slate-200">{human ? `${msg.meta?.sender_name ?? 'Support agent'}` : AGENT_LABELS[msg.agent_name ?? 'general'] ?? 'Assistant'}</span>
          {human && <Badge tone="green">Human agent</Badge>}
          {showMeta && msg.intent && <Badge tone="indigo">{msg.intent}</Badge>}
          {showMeta && msg.latency_ms != null && <span>{ms(msg.latency_ms)}</span>}
          {msg.meta?.degraded && <Badge tone="amber">AI offline – verified template</Badge>}
          {showMeta && v && <Badge tone={v.passed ? 'green' : 'amber'}>{v.passed ? 'validated' : v.action.replace(/_/g, ' ')}</Badge>}
        </div>
        <div className={cn('rounded-2xl rounded-tl-md px-4 py-3 shadow-sm ring-1', human ? 'bg-emerald-50 ring-emerald-200 dark:bg-emerald-500/10 dark:ring-emerald-500/30' : 'bg-white ring-slate-200 dark:bg-navy-900 dark:ring-navy-800')}>
          {streaming && !msg.content ? <TypingIndicator stage={stage} /> : <Markdown>{msg.content}</Markdown>}
          {streaming && msg.content && <span className="ml-0.5 inline-block h-4 w-1.5 animate-pulse bg-indigo-500 align-middle" aria-hidden />}
          {!streaming && <Citations items={msg.citations} />}
          {showMeta && v && !v.passed && v.violations.length > 0 && (
            <p className="mt-2 flex items-center gap-1 text-xs text-amber-700 dark:text-amber-300"><ShieldAlert className="h-3.5 w-3.5" /> {v.violations.map((x) => x.type).join(', ')}</p>
          )}
        </div>
        {!streaming && msg.actions?.length > 0 && onAction && (
          <div className="mt-2 flex flex-wrap gap-2">
            {msg.actions.map((a, i) => {
              const Icon = ACTION_ICONS[a.type] ?? Link2
              return (
                <button key={i} disabled={actionsDisabled} onClick={() => onAction(a)}
                  className={cn('inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium ring-1 transition disabled:opacity-50',
                    a.type === 'confirm_refund' ? 'bg-indigo-600 text-on-accent ring-indigo-600 hover:bg-indigo-500' : 'bg-white text-slate-700 ring-slate-200 hover:bg-slate-50 dark:bg-navy-900 dark:text-slate-200 dark:ring-navy-700 dark:hover:bg-navy-800')}>
                  <Icon className="h-3.5 w-3.5" /> {a.label}
                </button>
              )
            })}
          </div>
        )}
        {!streaming && !human && msg.id > 0 && (
          <div className="mt-1.5 flex items-center gap-1 text-slate-400">
            <span className="mr-1 text-[11px]">{timeAgo(msg.created_at)}</span>
            <button onClick={copy} className="rounded p-1 hover:bg-slate-100 hover:text-slate-600 dark:hover:bg-navy-800" aria-label="Copy response" title="Copy">
              {copied ? <Check className="h-3.5 w-3.5 text-emerald-500" /> : <Copy className="h-3.5 w-3.5" />}
            </button>
            {onFeedback && (
              <>
                <button onClick={() => onFeedback(true)} aria-pressed={feedback === true} aria-label="Helpful" title="Helpful" className={cn('rounded p-1 hover:bg-slate-100 dark:hover:bg-navy-800', feedback === true && 'text-emerald-600')}>
                  <ThumbsUp className="h-3.5 w-3.5" />
                </button>
                <button onClick={() => onFeedback(false)} aria-pressed={feedback === false} aria-label="Not helpful" title="Not helpful" className={cn('rounded p-1 hover:bg-slate-100 dark:hover:bg-navy-800', feedback === false && 'text-rose-600')}>
                  <ThumbsDown className="h-3.5 w-3.5" />
                </button>
              </>
            )}
            {isLastAssistant && onRegenerate && (
              <button onClick={onRegenerate} className="rounded p-1 hover:bg-slate-100 hover:text-slate-600 dark:hover:bg-navy-800" aria-label="Regenerate response" title="Regenerate">
                <RefreshCw className="h-3.5 w-3.5" />
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  )
}

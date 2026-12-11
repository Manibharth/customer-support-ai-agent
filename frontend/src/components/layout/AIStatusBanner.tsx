import { useQuery } from '@tanstack/react-query'
import { AlertTriangle } from 'lucide-react'
import { api } from '../../services/api'
import type { ReadyStatus } from '../../types/api'

export function useReady() {
  return useQuery({ queryKey: ['ready'], queryFn: () => api<ReadyStatus>('/ready'), refetchInterval: 30000, staleTime: 15000 })
}

/** Clearly reports local-AI unavailability while every non-AI feature keeps working. */
export function AIStatusBanner() {
  const { data } = useReady()
  if (!data || data.ai_available) return null
  const err = (data.checks?.ai as { error?: string } | undefined)?.error
  return (
    <div className="flex items-start gap-3 border-b border-amber-200 bg-amber-50 px-4 py-2.5 text-sm text-amber-900 lg:px-8 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-200" role="status">
      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
      <p>
        <span className="font-medium">Local AI is unavailable.</span> Orders, tickets and the knowledge base still work; chat answers use verified
        templates until Ollama is back. {err && <span className="opacity-80">({err})</span>}
      </p>
    </div>
  )
}

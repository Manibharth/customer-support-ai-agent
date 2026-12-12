import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { BellRing } from 'lucide-react'
import { api, errorMessage } from '../services/api'
import { toast } from '../stores/ui'
import { cn } from '../utils/format'
import { Card, CardHeader, Skeleton } from './ui/primitives'
import { ErrorState } from './ui/overlay'

interface Pref { type: string; label: string; enabled: boolean }

/** Choose which in-app notifications you receive (saved immediately to your account). */
export function NotificationPrefs() {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['notification-prefs'], queryFn: () => api<{ preferences: Pref[] }>('/auth/me/notification-preferences') })
  const save = useMutation({
    mutationFn: (prefs: Record<string, boolean>) => api<{ preferences: Pref[] }>('/auth/me/notification-preferences', { method: 'PATCH', body: { prefs } }),
    onSuccess: (d) => { qc.setQueryData(['notification-prefs'], d); toast.success('Notification preferences saved') },
    onError: (e) => toast.error('Could not save preferences', errorMessage(e)),
  })
  return (
    <Card>
      <CardHeader title={<span className="flex items-center gap-2"><BellRing className="h-4 w-4" /> Notifications</span>} description="Choose which in-app notifications you receive." />
      {q.isLoading ? <div className="space-y-2 p-5">{[1, 2, 3].map((i) => <Skeleton key={i} className="h-8" />)}</div> :
        q.isError ? <ErrorState message={errorMessage(q.error)} onRetry={() => q.refetch()} /> : (
          <ul className="divide-y divide-slate-100 dark:divide-navy-800">
            {q.data?.preferences.map((p) => (
              <li key={p.type} className="flex items-center justify-between gap-4 px-5 py-3">
                <span className="text-sm">{p.label}</span>
                <button type="button" role="switch" aria-checked={p.enabled} aria-label={p.label} disabled={save.isPending}
                  onClick={() => save.mutate({ [p.type]: !p.enabled })}
                  className={cn('relative h-6 w-11 shrink-0 rounded-full transition disabled:opacity-60', p.enabled ? 'bg-indigo-600' : 'bg-slate-300 dark:bg-navy-700')}>
                  <span className={cn('absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition', p.enabled ? 'left-[22px]' : 'left-0.5')} />
                </button>
              </li>
            ))}
          </ul>
        )}
    </Card>
  )
}

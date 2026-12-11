import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, errorMessage } from '../services/api'
import { toast } from '../stores/ui'
import type { SettingItem } from '../types/api'

export function useSettings() {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['settings'], queryFn: () => api<{ settings: SettingItem[] }>('/admin/settings') })
  const save = useMutation({
    mutationFn: (changes: Record<string, unknown>) => api<{ settings: SettingItem[] }>('/admin/settings', { method: 'PATCH', body: { changes } }),
    onSuccess: (d) => { qc.setQueryData(['settings'], { settings: d.settings }); qc.invalidateQueries({ queryKey: ['ai-agents'] }); toast.success('Settings saved') },
    onError: (e) => toast.error('Settings not saved', errorMessage(e)),
  })
  const byKey = Object.fromEntries((q.data?.settings ?? []).map((s) => [s.key, s])) as Record<string, SettingItem>
  return { ...q, byKey, save }
}

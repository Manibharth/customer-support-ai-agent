import { useEffect, useState } from 'react'
import { RotateCcw } from 'lucide-react'
import { useSettings } from '../hooks/useSettings'
import { useAuthStore } from '../stores/auth'
import type { SettingItem } from '../types/api'
import { Button, Input, Select, Skeleton, Textarea } from './ui/primitives'
import { ConfirmDialog } from './ui/overlay'

function label(key: string) {
  return key.split('.').slice(1).join(' ').replace(/_/g, ' ').replace(/^\w/, (c) => c.toUpperCase())
}

/** Renders editable controls for the given setting keys (type-aware), saving only changed values. */
export function SettingsForm({ keys, extra }: { keys: string[]; extra?: Record<string, { options: string[] }> }) {
  const { byKey, isLoading, save } = useSettings()
  const admin = useAuthStore((s) => s.user?.role === 'admin')
  const [draft, setDraft] = useState<Record<string, unknown>>({})
  const [confirmReset, setConfirmReset] = useState(false)
  useEffect(() => { setDraft({}) }, [byKey['ai.model']?.value])
  if (isLoading) return <div className="space-y-3">{keys.map((k) => <Skeleton key={k} className="h-14" />)}</div>
  const items = keys.map((k) => byKey[k]).filter(Boolean) as SettingItem[]
  const val = (s: SettingItem) => (s.key in draft ? draft[s.key] : s.value)
  const changed = Object.keys(draft).filter((k) => JSON.stringify(draft[k]) !== JSON.stringify(byKey[k]?.value))

  return (
    <form className="space-y-5" onSubmit={(e) => { e.preventDefault(); if (changed.length) save.mutate(Object.fromEntries(changed.map((k) => [k, draft[k]])), { onSuccess: () => setDraft({}) }) }}>
      {items.map((s) => {
        const v = val(s)
        const id = `setting-${s.key}`
        const options = extra?.[s.key]?.options ?? s.constraints.choices
        let control
        if (typeof s.default === 'boolean') {
          control = (
            <button type="button" id={id} role="switch" aria-checked={Boolean(v)} disabled={!admin} onClick={() => setDraft({ ...draft, [s.key]: !v })}
              className={`relative h-6 w-11 rounded-full transition ${v ? 'bg-indigo-600' : 'bg-slate-300 dark:bg-navy-700'}`}>
              <span className={`absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition ${v ? 'left-[22px]' : 'left-0.5'}`} />
            </button>
          )
        } else if (options) {
          control = <Select id={id} value={String(v)} disabled={!admin} onChange={(e) => setDraft({ ...draft, [s.key]: e.target.value })}>{options.map((o) => <option key={o} value={o}>{o}</option>)}</Select>
        } else if (typeof s.default === 'number') {
          const isFloat = !Number.isInteger(s.default) || (s.constraints.max ?? 2) <= 1
          control = (
            <div className="flex items-center gap-3">
              {s.constraints.max !== undefined && s.constraints.max <= 1 && (
                <input type="range" min={s.constraints.min} max={s.constraints.max} step={0.05} value={Number(v)} disabled={!admin} onChange={(e) => setDraft({ ...draft, [s.key]: Number(e.target.value) })} className="flex-1 accent-indigo-600" aria-label={label(s.key)} />
              )}
              <Input id={id} type="number" className="w-32" min={s.constraints.min} max={s.constraints.max} step={isFloat ? 0.05 : 1} value={String(v)} disabled={!admin}
                onChange={(e) => setDraft({ ...draft, [s.key]: e.target.value === '' ? '' : Number(e.target.value) })} />
            </div>
          )
        } else if (typeof s.default === 'string' && (s.constraints.max_len ?? 0) > 200) {
          control = <Textarea id={id} rows={3} value={String(v)} disabled={!admin} maxLength={s.constraints.max_len} onChange={(e) => setDraft({ ...draft, [s.key]: e.target.value })} />
        } else {
          control = <Input id={id} value={String(v)} disabled={!admin} onChange={(e) => setDraft({ ...draft, [s.key]: e.target.value })} />
        }
        return (
          <div key={s.key} className="grid gap-2 sm:grid-cols-5 sm:items-center">
            <div className="sm:col-span-2">
              <label htmlFor={id} className="text-sm font-medium">{label(s.key)}</label>
              <p className="text-xs text-slate-500">{s.description}</p>
            </div>
            <div className="flex items-center gap-2 sm:col-span-3">
              <div className="flex-1">{control}</div>
              {admin && JSON.stringify(v) !== JSON.stringify(s.default) && (
                <button type="button" title={`Reset to default (${String(s.default)})`} aria-label={`Reset ${label(s.key)}`} onClick={() => setDraft({ ...draft, [s.key]: s.default })} className="rounded p-1 text-slate-400 hover:text-slate-600"><RotateCcw className="h-4 w-4" /></button>
              )}
            </div>
          </div>
        )
      })}
      {admin ? (
        <div className="flex flex-wrap justify-end gap-2 border-t border-slate-100 pt-4 dark:border-navy-800">
          <Button variant="ghost" className="mr-auto" disabled={!items.some((s) => JSON.stringify(s.value) !== JSON.stringify(s.default))} onClick={() => setConfirmReset(true)}
            icon={<RotateCcw className="h-4 w-4" />}>Reset to defaults</Button>
          <Button variant="secondary" disabled={!changed.length} onClick={() => setDraft({})}>Discard</Button>
          <Button type="submit" loading={save.isPending} disabled={!changed.length}>Save {changed.length ? `(${changed.length})` : ''}</Button>
        </div>
      ) : <p className="text-xs text-slate-500">Only administrators can change these settings.</p>}
      <ConfirmDialog open={confirmReset} onClose={() => setConfirmReset(false)} loading={save.isPending} confirmLabel="Reset to defaults"
        title="Reset these settings to their defaults?" description={`Restores: ${items.filter((s) => JSON.stringify(s.value) !== JSON.stringify(s.default)).map((s) => label(s.key)).join(', ') || 'nothing (already default)'}.`}
        onConfirm={() => save.mutate(Object.fromEntries(items.filter((s) => JSON.stringify(s.value) !== JSON.stringify(s.default)).map((s) => [s.key, s.default])),
          { onSuccess: () => { setDraft({}); setConfirmReset(false) } })} />
    </form>
  )
}

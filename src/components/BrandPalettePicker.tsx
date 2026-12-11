import { useEffect, useState } from 'react'
import { Check } from 'lucide-react'
import { useSettings } from '../hooks/useSettings'
import { useAuthStore } from '../stores/auth'
import { useUIStore } from '../stores/ui'
import { PALETTES } from '../styles/palettes'
import { cn } from '../utils/format'
import { Button } from './ui/primitives'

/**
 * Site-wide colour palette from the "Premium Website Colour Combos" guide.
 * Clicking a palette previews it instantly; Save applies it for every visitor.
 */
export function BrandPalettePicker() {
  const { byKey, save } = useSettings()
  const admin = useAuthStore((s) => s.user?.role === 'admin')
  const { brand, setBrand } = useUIStore()
  const saved = (byKey['app.brand_palette']?.value as string | undefined) ?? brand
  const [choice, setChoice] = useState(saved)

  useEffect(() => setChoice(saved), [saved])
  // Leaving the page without saving restores the saved palette.
  useEffect(() => () => useUIStore.getState().setBrand(saved), [saved])

  const pick = (id: string) => {
    setChoice(id)
    setBrand(id, false)
  }
  return (
    <div>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3" role="radiogroup" aria-label="Website colour palette">
        {PALETTES.map((p) => {
          const active = choice === p.id
          return (
            <button key={p.id} type="button" role="radio" aria-checked={active} disabled={!admin} onClick={() => pick(p.id)}
              className={cn('group rounded-xl p-3 text-left ring-1 transition disabled:cursor-not-allowed',
                active ? 'bg-slate-50 ring-2 ring-indigo-600 dark:bg-navy-800' : 'ring-slate-200 hover:ring-slate-300 dark:ring-navy-700 dark:hover:ring-navy-600')}>
              <div className="flex h-14 overflow-hidden rounded-lg ring-1 ring-black/5" aria-hidden>
                {p.swatches.map((c, i) => (
                  <span key={c + i} style={{ background: c, flexGrow: [6, 3, 1, 1][i] }} />
                ))}
              </div>
              <div className="mt-2 flex items-start justify-between gap-2">
                <div>
                  <p className="text-sm font-semibold">{p.name}</p>
                  <p className="text-xs text-slate-500 dark:text-slate-400">Combo {p.combo} · {p.feel}</p>
                </div>
                {active && <span className="rounded-full bg-indigo-600 p-0.5 text-on-accent"><Check className="h-3.5 w-3.5" /></span>}
              </div>
            </button>
          )
        })}
      </div>
      {admin ? (
        <div className="mt-4 flex flex-wrap items-center justify-end gap-2 border-t border-slate-100 pt-4 dark:border-navy-800">
          {choice !== saved && <p className="mr-auto text-xs text-slate-500">Previewing. Save to apply it for everyone.</p>}
          <Button variant="secondary" disabled={choice === saved} onClick={() => pick(saved)}>Reset</Button>
          <Button disabled={choice === saved} loading={save.isPending}
            onClick={() => save.mutate({ 'app.brand_palette': choice }, { onSuccess: () => setBrand(choice) })}>Save palette</Button>
        </div>
      ) : <p className="mt-3 text-xs text-slate-500">Only administrators can change the palette.</p>}
    </div>
  )
}

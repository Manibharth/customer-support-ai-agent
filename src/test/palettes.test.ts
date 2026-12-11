import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'
import { DEFAULT_PALETTE, PALETTES } from '../styles/palettes'
import { useUIStore } from '../stores/ui'

const css = readFileSync(resolve(__dirname, '../styles/palettes.css'), 'utf8')

describe('brand palettes (Premium Website Colour Combos guide)', () => {
  it('ships all 10 combos with 4 guide swatches each', () => {
    expect(PALETTES).toHaveLength(10)
    expect(PALETTES.map((p) => p.combo)).toEqual(['01', '02', '03', '04', '05', '06', '07', '08', '09', '10'])
    for (const p of PALETTES) expect(p.swatches.every((c) => /^#[0-9A-F]{6}$/i.test(c))).toBe(true)
  })
  it('defines light and dark tokens for every palette', () => {
    for (const p of PALETTES) {
      expect(css).toContain(`:root[data-brand="${p.id}"] {`)
      expect(css).toContain(`:root[data-brand="${p.id}"].dark {`)
    }
    expect(css).toMatch(/:root, :root\[data-brand="dark-tech-violet"\]/)
    expect(DEFAULT_PALETTE).toBe('dark-tech-violet')
  })
  it('keeps the exact guide colours for the default palette', () => {
    const block = css.slice(css.indexOf(':root, :root[data-brand="dark-tech-violet"]'))
    expect(block).toContain('--brand-indigo-600: #7457FF;') // Electric Violet buttons
    expect(block).toContain('--brand-navy-950: #0A0A12;') // Void background (dark)
    expect(block).toContain('--brand-slate-900: #1A1A2E;') // Deep Indigo text
  })
  it('applies a palette to the document and rejects unknown ids', () => {
    useUIStore.getState().setBrand('sage-sand', false)
    expect(document.documentElement.dataset.brand).toBe('sage-sand')
    useUIStore.getState().setBrand('not-a-palette', false)
    expect(document.documentElement.dataset.brand).toBe(DEFAULT_PALETTE)
  })
})

import { describe, expect, it } from 'vitest'
import { parseSSE } from '../services/sse'
import { buildQuery } from '../services/api'
import { bytes, initials, money, titleCase, toDate, ms } from '../utils/format'
import { validateAttachment } from '../components/chat/Composer'
import { validateKbFile } from '../pages/admin/Knowledge'
import { passwordProblems } from '../pages/public/Auth'
import { safeHref } from '../components/chat/Markdown'

describe('parseSSE', () => {
  it('parses complete events and keeps the remainder', () => {
    const buf = 'event: meta\ndata: {"conversation_id": 7}\n\nevent: token\ndata: {"text":"Hel"}\n\n: keep-alive\n\nevent: token\ndata: {"te'
    const { events, rest } = parseSSE(buf)
    expect(events).toEqual([
      { event: 'meta', data: { conversation_id: 7 } },
      { event: 'token', data: { text: 'Hel' } },
    ])
    expect(rest).toBe('event: token\ndata: {"te')
  })
  it('ignores malformed JSON', () => {
    expect(parseSSE('event: token\ndata: {oops}\n\n').events).toEqual([])
  })
})

describe('formatting helpers', () => {
  it('treats naive API timestamps as UTC', () => {
    expect(toDate('2026-01-02T03:04:05')?.toISOString()).toBe('2026-01-02T03:04:05.000Z')
    expect(toDate(null)).toBeNull()
  })
  it('formats money, bytes, durations and names', () => {
    expect(money(1234.5, 'USD')).toContain('1,234.50')
    expect(bytes(2048)).toBe('2.0 KB')
    expect(ms(1500)).toBe('1.5s')
    expect(ms(250)).toBe('250ms')
    expect(titleCase('in_progress')).toBe('In Progress')
    expect(initials('Ava Thompson (Demo)')).toBe('AT')
  })
  it('builds query strings without empty values', () => {
    expect(buildQuery({ a: 1, b: '', c: undefined, d: 'x y' })).toBe('?a=1&d=x+y')
    expect(buildQuery({})).toBe('')
  })
})

describe('client-side validation', () => {
  it('validates chat attachments', () => {
    expect(validateAttachment(new File(['x'], 'a.png', { type: 'image/png' }))).toBeNull()
    expect(validateAttachment(new File(['x'], 'a.exe', { type: 'application/x-msdownload' }))).toMatch(/Only/)
    expect(validateAttachment(new File([], 'a.txt', { type: 'text/plain' }))).toMatch(/empty/)
  })
  it('validates knowledge base uploads', () => {
    expect(validateKbFile(new File(['x'], 'policy.md'))).toBeNull()
    expect(validateKbFile(new File(['x'], 'policy.docx'))).toBeNull()
    expect(validateKbFile(new File(['x'], 'virus.exe'))).toMatch(/Allowed/)
  })
  it('enforces the password policy', () => {
    expect(passwordProblems('short')).toMatch(/10/)
    expect(passwordProblems('alllowercaseletters')).toMatch(/three/)
    expect(passwordProblems('Good-Password-1')).toBeNull()
  })
  it('only allows safe link targets', () => {
    expect(safeHref('/app/orders')).toBe('/app/orders')
    expect(safeHref('https://example.com')).toBe('https://example.com')
    expect(safeHref('javascript:alert(1)')).toBeNull()
    expect(safeHref('//evil.com')).toBeNull()
    expect(safeHref('data:text/html,hi')).toBeNull()
  })
})

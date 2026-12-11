import { describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { Markdown } from '../components/chat/Markdown'
import { ChatMessageItem } from '../components/chat/ChatMessage'
import { StatusBadge } from '../components/ui/primitives'
import type { ChatMessage } from '../types/api'

const wrap = (ui: React.ReactNode) => render(<MemoryRouter>{ui}</MemoryRouter>)

describe('Markdown sanitisation', () => {
  it('never renders raw HTML or script', () => {
    const { container } = wrap(<Markdown>{'Hello <script>alert(1)</script><img src=x onerror=alert(1)> **bold**'}</Markdown>)
    expect(container.querySelector('script')).toBeNull()
    expect(container.querySelector('img')).toBeNull()
    expect(container.querySelector('strong')?.textContent).toBe('bold')
  })
  it('drops javascript: links but keeps safe ones', () => {
    const { container } = wrap(<Markdown>{'[bad](javascript:alert(1)) [good](https://example.com)'}</Markdown>)
    const links = Array.from(container.querySelectorAll('a'))
    expect(links).toHaveLength(1)
    expect(links[0].getAttribute('href')).toBe('https://example.com')
    expect(links[0].getAttribute('rel')).toContain('noopener')
  })
})

const baseMsg: ChatMessage = {
  id: 10, conversation_id: 1, role: 'assistant', content: 'You can request a refund within 30 days [1]', agent_name: 'faq',
  intent: 'faq', citations: [{ document_id: 1, chunk_id: 5, title: 'Refund Policy', score: 0.81, snippet: 'Refunds within 30 days of delivery' }],
  actions: [{ type: 'request_human', label: 'Talk to a human agent' }], meta: { validation: { passed: true, action: 'none', violations: [] } },
  attachments: [], created_at: '2026-01-01T00:00:00',
}

describe('ChatMessageItem', () => {
  it('shows agent, citations and actions, and reports feedback', async () => {
    const onAction = vi.fn()
    const onFeedback = vi.fn()
    wrap(<ChatMessageItem msg={baseMsg} onAction={onAction} onFeedback={onFeedback} />)
    expect(screen.getByText('FAQ agent')).toBeInTheDocument()
    const cite = screen.getByRole('button', { name: /Refund Policy/ })
    await userEvent.click(cite)
    expect(screen.getByText(/Refunds within 30 days of delivery/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Talk to a human agent' }))
    expect(onAction).toHaveBeenCalledWith(baseMsg.actions[0])
    await userEvent.click(screen.getByRole('button', { name: 'Helpful' }))
    expect(onFeedback).toHaveBeenCalledWith(true)
  })
  it('renders human agent replies distinctly', () => {
    wrap(<ChatMessageItem msg={{ ...baseMsg, role: 'agent', agent_name: 'human', meta: { sender_name: 'Maya' }, citations: [], actions: [] }} />)
    expect(screen.getByText('Maya')).toBeInTheDocument()
    expect(screen.getByText('Human agent')).toBeInTheDocument()
  })
  it('shows a typing indicator while streaming an empty message', () => {
    wrap(<ChatMessageItem msg={{ ...baseMsg, id: -2, content: '' }} streaming stage="Searching the knowledge base" />)
    expect(screen.getByRole('status')).toHaveTextContent('Searching the knowledge base')
  })
})

describe('StatusBadge', () => {
  it('humanises statuses', () => {
    render(<StatusBadge value="in_progress" />)
    expect(screen.getByText('in progress')).toBeInTheDocument()
  })
})

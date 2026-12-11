import { apiFetch } from './api'

export interface SSEEvent {
  event: string
  data: Record<string, unknown>
}

/** Parse a text/event-stream buffer. Returns complete events and the unconsumed remainder. */
export function parseSSE(buffer: string): { events: SSEEvent[]; rest: string } {
  const events: SSEEvent[] = []
  const blocks = buffer.split(/\r?\n\r?\n/)
  const rest = blocks.pop() ?? ''
  for (const block of blocks) {
    let event = 'message'
    const data: string[] = []
    for (const line of block.split(/\r?\n/)) {
      if (line.startsWith(':')) continue
      if (line.startsWith('event:')) event = line.slice(6).trim()
      else if (line.startsWith('data:')) data.push(line.slice(5).trimStart())
    }
    if (!data.length) continue
    try {
      events.push({ event, data: JSON.parse(data.join('\n')) })
    } catch {
      /* ignore malformed event */
    }
  }
  return { events, rest }
}

/** POST + stream Server-Sent Events (EventSource cannot POST or send Authorization headers). */
export async function streamPost(
  path: string,
  body: unknown,
  onEvent: (e: SSEEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const res = await apiFetch(path, { method: 'POST', body, signal })
  if (!res.body) throw new Error('Streaming not supported by this browser')
  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    const { events, rest } = parseSSE(buffer)
    buffer = rest
    events.forEach(onEvent)
  }
  if (buffer.trim()) parseSSE(buffer + '\n\n').events.forEach(onEvent)
}

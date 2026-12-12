import { useRef, useState, type KeyboardEvent } from 'react'
import { Loader2, Paperclip, SendHorizonal, Square, X } from 'lucide-react'
import { api, errorMessage } from '../../services/api'
import { toast } from '../../stores/ui'
import type { Attachment } from '../../types/api'
import { bytes } from '../../utils/format'

const ALLOWED = ['image/png', 'image/jpeg', 'image/webp', 'application/pdf', 'text/plain']
const MAX_BYTES = 5 * 1024 * 1024

export function validateAttachment(file: File): string | null {
  if (!ALLOWED.includes(file.type)) return 'Only PNG, JPG, WEBP, PDF and TXT files are allowed.'
  if (file.size > MAX_BYTES) return 'Attachments must be 5 MB or smaller.'
  if (file.size === 0) return 'The file is empty.'
  return null
}

export function Composer({ onSend, disabled, onStop, stopping, placeholder = 'Ask about orders, billing, refunds or products…' }: {
  onSend: (text: string, attachments: Attachment[]) => void
  disabled?: boolean
  /** When set (while the assistant is answering) the send button becomes a Stop button. */
  onStop?: () => void
  stopping?: boolean
  placeholder?: string
}) {
  const [text, setText] = useState('')
  const [atts, setAtts] = useState<Attachment[]>([])
  const [uploading, setUploading] = useState(false)
  const ref = useRef<HTMLTextAreaElement>(null)
  const fileRef = useRef<HTMLInputElement>(null)

  const send = () => {
    const t = text.trim()
    if ((!t && !atts.length) || disabled || uploading) return
    onSend(t, atts)
    setText('')
    setAtts([])
    if (ref.current) ref.current.style.height = 'auto'
  }
  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault()
      send()
    }
  }
  const upload = async (files: FileList | null) => {
    if (!files?.length) return
    const file = files[0]
    const problem = validateAttachment(file)
    if (problem) return toast.error('Attachment rejected', problem)
    if (atts.length >= 3) return toast.error('Up to 3 attachments per message')
    const form = new FormData()
    form.append('file', file)
    setUploading(true)
    try {
      const a = await api<Attachment>('/chat/attachments', { method: 'POST', form })
      setAtts((x) => [...x, a])
    } catch (err) {
      toast.error('Upload failed', errorMessage(err))
    } finally {
      setUploading(false)
      if (fileRef.current) fileRef.current.value = ''
    }
  }

  return (
    <div className="rounded-2xl bg-white p-2 shadow-sm ring-1 ring-slate-200 focus-within:ring-2 focus-within:ring-indigo-500/40 dark:bg-navy-900 dark:ring-navy-700">
      {atts.length > 0 && (
        <div className="flex flex-wrap gap-1.5 px-2 pt-1">
          {atts.map((a) => (
            <span key={a.id} className="inline-flex items-center gap-1 rounded-md bg-slate-100 px-2 py-1 text-xs dark:bg-navy-800">
              {a.filename} <span className="text-slate-400">{bytes(a.size_bytes)}</span>
              <button onClick={() => setAtts((x) => x.filter((y) => y.id !== a.id))} aria-label={`Remove ${a.filename}`}><X className="h-3 w-3" /></button>
            </span>
          ))}
        </div>
      )}
      <div className="flex items-end gap-1">
        <button type="button" onClick={() => fileRef.current?.click()} disabled={disabled || uploading}
          className="rounded-lg p-2.5 text-slate-400 hover:bg-slate-100 hover:text-slate-600 disabled:opacity-50 dark:hover:bg-navy-800" aria-label="Attach a file">
          {uploading ? <Loader2 className="h-5 w-5 animate-spin" /> : <Paperclip className="h-5 w-5" />}
        </button>
        <input ref={fileRef} type="file" className="hidden" accept=".png,.jpg,.jpeg,.webp,.pdf,.txt" onChange={(e) => upload(e.target.files)} />
        <textarea
          ref={ref}
          rows={1}
          value={text}
          maxLength={4000}
          onChange={(e) => {
            setText(e.target.value)
            e.target.style.height = 'auto'
            e.target.style.height = `${Math.min(e.target.scrollHeight, 180)}px`
          }}
          onKeyDown={onKey}
          placeholder={placeholder}
          aria-label="Message"
          className="max-h-44 flex-1 resize-none bg-transparent px-2 py-2.5 text-[0.95rem] placeholder:text-slate-400 focus:outline-none"
        />
        {onStop ? (
          <button type="button" onClick={onStop} disabled={stopping}
            className="rounded-xl bg-indigo-600 p-2.5 text-on-accent transition hover:bg-indigo-500 disabled:opacity-60" aria-label="Stop generating" title="Stop generating">
            {stopping ? <Loader2 className="h-5 w-5 animate-spin" /> : <Square className="h-5 w-5 fill-current" />}
          </button>
        ) : (
        <button type="button" onClick={send} disabled={disabled || uploading || (!text.trim() && !atts.length)}
          className="rounded-xl bg-indigo-600 p-2.5 text-on-accent transition hover:bg-indigo-500 disabled:bg-slate-200 disabled:text-slate-400 dark:disabled:bg-navy-800" aria-label="Send message">
          <SendHorizonal className="h-5 w-5" />
        </button>
        )}
      </div>
      <p className="px-2 pb-1 text-[11px] text-slate-400">Enter to send · Shift+Enter for a new line · Never share passwords or full card numbers.</p>
    </div>
  )
}

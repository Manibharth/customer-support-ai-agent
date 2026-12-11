import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import rehypeSanitize, { defaultSchema } from 'rehype-sanitize'
import { useNavigate } from 'react-router'

// Raw HTML is never rendered (react-markdown default) and the hast tree is sanitised as defence in depth.
const schema = {
  ...defaultSchema,
  protocols: { ...defaultSchema.protocols, href: ['http', 'https', 'mailto'] },
}

export function safeHref(href?: string): string | null {
  if (!href) return null
  if (href.startsWith('/') && !href.startsWith('//')) return href
  try {
    const u = new URL(href)
    return ['http:', 'https:', 'mailto:'].includes(u.protocol) ? href : null
  } catch {
    return null
  }
}

export function Markdown({ children, className = 'prose-chat' }: { children: string; className?: string }) {
  const navigate = useNavigate()
  return (
    <div className={className}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        rehypePlugins={[[rehypeSanitize, schema]]}
        components={{
          a: ({ href, children: c }) => {
            const safe = safeHref(href)
            if (!safe) return <span>{c}</span>
            if (safe.startsWith('/')) {
              return <a href={safe} onClick={(e) => { e.preventDefault(); navigate(safe) }}>{c}</a>
            }
            return <a href={safe} target="_blank" rel="noopener noreferrer nofollow">{c}</a>
          },
          img: () => null,
        }}
      >
        {children}
      </ReactMarkdown>
    </div>
  )
}

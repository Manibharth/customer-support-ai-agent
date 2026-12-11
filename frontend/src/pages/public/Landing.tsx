import { Link } from 'react-router'
import {
  ArrowRight, BookOpenCheck, Bot, Cpu, Headset, LineChart, Lock, MessageSquareText, PackageSearch, RotateCcw,
  ShieldCheck, Sparkles, Ticket, Moon, Sun,
} from 'lucide-react'
import { Logo } from '../../components/layout/AppShell'
import { useAuthStore } from '../../stores/auth'
import { useUIStore } from '../../stores/ui'
import { homeFor } from '../../hooks/useAuth'

const FEATURES = [
  { icon: Bot, title: 'Multi-agent AI', text: 'A supervisor routes every message to specialised FAQ, order, billing, refund, technical and escalation agents.' },
  { icon: BookOpenCheck, title: 'Grounded answers', text: 'Hybrid retrieval over your help center with inline citations — and an honest “I don’t know” when nothing matches.' },
  { icon: PackageSearch, title: 'Real account data', text: 'Order status, tracking, invoices and refund eligibility come from the database, never from the model’s imagination.' },
  { icon: Headset, title: 'Human hand-off', text: 'Escalations create a ticket, summarise the conversation and notify the least-busy support agent.' },
  { icon: ShieldCheck, title: 'Safety by design', text: 'Scoped tools, prompt-injection defences, response validation, redaction and full audit trails.' },
  { icon: LineChart, title: 'Live analytics', text: 'Resolution rate, escalations, CSAT, response times and agent performance — all computed from real records.' },
]

const STEPS = [
  { n: '01', title: 'Ask anything', text: 'Customers chat in plain language — “Where is my order?”, “My payment failed”, “I want a refund”.' },
  { n: '02', title: 'Agents collaborate', text: 'Intent is classified, the right specialist calls secure tools or searches the knowledge base, and a validator checks the reply.' },
  { n: '03', title: 'Resolved or routed', text: 'Most questions are answered instantly; the rest become tickets with full context for your human team.' },
]

function ChatPreview() {
  return (
    <div className="relative mx-auto w-full max-w-md">
      <div aria-hidden className="absolute -inset-10 -z-10 rounded-full blur-3xl" style={{ background: 'radial-gradient(closest-side, color-mix(in oklab, var(--color-indigo-600) 32%, transparent), transparent)' }} />
      <div className="overflow-hidden rounded-2xl bg-white shadow-2xl ring-1 ring-slate-200 dark:bg-navy-900 dark:ring-navy-700">
        <div className="flex items-center gap-3 border-b border-slate-100 px-4 py-3 dark:border-navy-800">
          <span className="flex h-8 w-8 items-center justify-center rounded-full bg-navy-900 text-indigo-300 dark:bg-navy-700"><Sparkles className="h-4 w-4" /></span>
          <div>
            <p className="text-sm font-semibold">Support assistant</p>
            <p className="flex items-center gap-1 text-[11px] text-emerald-600"><span className="h-1.5 w-1.5 rounded-full bg-emerald-500" /> Running locally</p>
          </div>
        </div>
        <div className="space-y-3 bg-slate-50 p-4 text-sm dark:bg-navy-950/50">
          <div className="ml-auto max-w-[80%] rounded-2xl rounded-br-md bg-navy-900 px-3.5 py-2 text-navy-50 dark:bg-navy-700">Where is my order?</div>
          <div className="max-w-[88%] rounded-2xl rounded-bl-md bg-white px-3.5 py-2.5 shadow-sm ring-1 ring-slate-200 dark:bg-navy-900 dark:ring-navy-700">
            <p><b>ORD-123456</b> has shipped with Demo Express. Estimated delivery: <b>Thursday</b>.</p>
            <p className="mt-2 inline-flex items-center gap-1 rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-700 dark:bg-navy-800 dark:text-slate-200"><PackageSearch className="h-3 w-3" /> Order agent · verified</p>
          </div>
          <div className="ml-auto max-w-[80%] rounded-2xl rounded-br-md bg-navy-900 px-3.5 py-2 text-navy-50 dark:bg-navy-700">What’s your return policy?</div>
          <div className="max-w-[88%] rounded-2xl rounded-bl-md bg-white px-3.5 py-2.5 shadow-sm ring-1 ring-slate-200 dark:bg-navy-900 dark:ring-navy-700">
            You can request a refund within 30 days of delivery <span className="text-indigo-700">[1]</span>
            <div className="mt-2 rounded-lg bg-slate-50 px-2 py-1 text-[11px] text-slate-500 dark:bg-navy-800">[1] Refund and Return Policy</div>
          </div>
        </div>
      </div>
    </div>
  )
}

export default function Landing() {
  const { status, user } = useAuthStore()
  const { theme, toggleTheme } = useUIStore()
  const authed = status === 'authenticated' && user
  return (
    <div className="min-h-screen bg-white dark:bg-navy-950">
      <header className="sticky top-0 z-30 border-b border-slate-100 bg-white/80 backdrop-blur dark:border-navy-800 dark:bg-navy-950/80">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-4">
          <div className="rounded-lg bg-navy-900 px-2 py-1"><Logo /></div>
          <nav className="hidden items-center gap-8 text-sm text-slate-600 md:flex dark:text-slate-300">
            <a href="#features" className="hover:text-slate-900 dark:hover:text-slate-50">Features</a>
            <a href="#how" className="hover:text-slate-900 dark:hover:text-slate-50">How it works</a>
            <a href="#privacy" className="hover:text-slate-900 dark:hover:text-slate-50">Privacy</a>
          </nav>
          <div className="flex items-center gap-2">
            <button onClick={toggleTheme} className="rounded-lg p-2 text-slate-500 hover:bg-slate-100 dark:hover:bg-navy-800" aria-label="Toggle dark mode">
              {theme === 'dark' ? <Sun className="h-5 w-5" /> : <Moon className="h-5 w-5" />}
            </button>
            {authed ? (
              <Link to={homeFor(user.role)} className="inline-flex h-9 items-center rounded-lg bg-indigo-600 px-4 text-sm font-medium text-on-accent hover:bg-indigo-500">Open dashboard</Link>
            ) : (
              <>
                <Link to="/login" className="hidden h-9 items-center rounded-lg px-3 text-sm font-medium text-slate-700 hover:bg-slate-100 sm:inline-flex dark:text-slate-200 dark:hover:bg-navy-800">Sign in</Link>
                <Link to="/register" className="inline-flex h-9 items-center rounded-lg bg-indigo-600 px-4 text-sm font-medium text-on-accent hover:bg-indigo-500">Get started</Link>
              </>
            )}
          </div>
        </div>
      </header>

      <section className="relative overflow-hidden">
        
        <div className="mx-auto grid max-w-6xl items-center gap-14 px-4 py-16 lg:grid-cols-2 lg:py-24">
          <div>
            <span className="inline-flex items-center gap-2 rounded-full bg-white px-3 py-1 text-xs font-medium text-slate-700 ring-1 ring-slate-200 dark:bg-navy-900 dark:text-slate-200 dark:ring-navy-700">
              <Cpu className="h-3.5 w-3.5" /> Private AI · runs on your own machine
            </span>
            <h1 className="mt-6 text-4xl font-semibold leading-[1.1] tracking-tight text-slate-900 sm:text-[3.4rem] dark:text-slate-50">
              Customer support that answers instantly and escalates wisely.
            </h1>
            <p className="mt-5 max-w-xl text-lg leading-8 text-slate-600 dark:text-slate-300">
              An autonomous team of AI agents resolves order, billing, refund and product questions from your real data and help center — and hands everything else to your people with full context.
            </p>
            <div className="mt-8 flex flex-wrap gap-3">
              <Link to={authed ? homeFor(user.role) : '/register'} className="inline-flex h-12 items-center gap-2 rounded-xl bg-indigo-600 px-6 font-medium text-on-accent shadow-sm hover:bg-indigo-500">
                {authed ? 'Go to your dashboard' : 'Create a free account'} <ArrowRight className="h-4 w-4" />
              </Link>
              {!authed && (
                <Link to="/login" className="inline-flex h-12 items-center rounded-xl px-6 font-medium text-slate-700 ring-1 ring-slate-200 hover:bg-slate-50 dark:text-slate-200 dark:ring-navy-700 dark:hover:bg-navy-900">Sign in</Link>
              )}
            </div>
            <dl className="mt-10 grid max-w-md grid-cols-3 gap-6 text-sm">
              {[['10', 'specialised agents'], ['13', 'secured tools'], ['0', 'cloud API calls']].map(([n, l]) => (
                <div key={l}><dt className="text-2xl font-semibold text-slate-900 dark:text-slate-50">{n}</dt><dd className="text-slate-500 dark:text-slate-400">{l}</dd></div>
              ))}
            </dl>
          </div>
          <ChatPreview />
        </div>
      </section>

      <section id="features" className="border-t border-slate-100 bg-slate-50 py-20 dark:border-navy-800 dark:bg-navy-900/40">
        <div className="mx-auto max-w-6xl px-4">
          <div className="max-w-2xl">
            <p className="text-sm font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">Everything a support desk needs</p>
            <h2 className="mt-2 text-3xl font-semibold tracking-tight text-slate-900 dark:text-slate-50">One platform for customers, agents and admins</h2>
          </div>
          <div className="mt-12 grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
            {FEATURES.map((f) => (
              <div key={f.title} className="rounded-2xl bg-white p-6 shadow-sm ring-1 ring-slate-200 transition hover:-translate-y-0.5 hover:shadow-md dark:bg-navy-900 dark:ring-navy-800">
                <span className="inline-flex rounded-xl bg-slate-100 p-2.5 text-slate-900 dark:bg-navy-800 dark:text-slate-100"><f.icon className="h-5 w-5" /></span>
                <h3 className="mt-4 font-semibold text-slate-900 dark:text-slate-50">{f.title}</h3>
                <p className="mt-2 text-sm leading-6 text-slate-600 dark:text-slate-400">{f.text}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section id="how" className="py-20">
        <div className="mx-auto max-w-6xl px-4">
          <h2 className="text-3xl font-semibold tracking-tight text-slate-900 dark:text-slate-50">How it works</h2>
          <div className="mt-10 grid gap-8 md:grid-cols-3">
            {STEPS.map((s) => (
              <div key={s.n} className="relative">
                <span className="text-5xl font-semibold text-slate-200 dark:text-navy-700">{s.n}</span>
                <h3 className="mt-2 text-lg font-semibold text-slate-900 dark:text-slate-50">{s.title}</h3>
                <p className="mt-2 text-sm leading-6 text-slate-600 dark:text-slate-400">{s.text}</p>
              </div>
            ))}
          </div>
          <div className="mt-12 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {[[MessageSquareText, 'Streaming chat with citations'], [Ticket, 'Tickets & assignment'], [RotateCcw, 'Refunds with explicit approval'], [Headset, 'Human support inbox']].map(([Icon, label]) => {
              const I = Icon as typeof Ticket
              return (
                <div key={label as string} className="flex items-center gap-3 rounded-xl px-4 py-3 ring-1 ring-slate-200 dark:ring-navy-800">
                  <I className="h-5 w-5 text-slate-500 dark:text-slate-400" /><span className="text-sm font-medium">{label as string}</span>
                </div>
              )
            })}
          </div>
        </div>
      </section>

      <section id="privacy" className="bg-navy-900 py-20 text-navy-50">
        <div className="mx-auto grid max-w-6xl items-center gap-10 px-4 lg:grid-cols-2">
          <div>
            <Lock className="h-8 w-8 text-navy-200" />
            <h2 className="mt-4 text-3xl font-semibold tracking-tight">Your data never leaves your machine</h2>
            <p className="mt-4 leading-7 text-navy-200">
              Inference runs on a local Qwen 2.5 model through Ollama, embeddings with Nomic Embed, vectors in ChromaDB and records in SQLite.
              No paid APIs, no cloud round-trips — and if the AI is offline, tickets, orders and the help center keep working.
            </p>
          </div>
          <div className="grid grid-cols-2 gap-4 text-sm">
            {['Argon2 password hashing', 'JWT + rotating refresh tokens', 'Role-based access control', 'Prompt-injection defences', 'Response validation', 'Audit logging'].map((x) => (
              <div key={x} className="flex items-center gap-2 rounded-xl bg-navy-800/60 px-4 py-3 ring-1 ring-navy-700"><ShieldCheck className="h-4 w-4 text-emerald-400" />{x}</div>
            ))}
          </div>
        </div>
      </section>

      <footer className="border-t border-slate-100 py-8 text-center text-sm text-slate-500 dark:border-navy-800">
        Lumora Support — a local demonstration project. Orders, payments and customers shown in the app are clearly labelled demo data.
      </footer>
    </div>
  )
}

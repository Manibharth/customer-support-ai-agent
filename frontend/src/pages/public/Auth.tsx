import { useState, type FormEvent, type ReactNode } from 'react'
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router'
import { Eye, EyeOff } from 'lucide-react'
import { Logo } from '../../components/layout/AppShell'
import { Button, Field, Input } from '../../components/ui/primitives'
import { homeFor, useAuth } from '../../hooks/useAuth'
import { api, errorMessage } from '../../services/api'
import { toast } from '../../stores/ui'

function AuthFrame({ title, subtitle, children, footer }: { title: string; subtitle: string; children: ReactNode; footer: ReactNode }) {
  return (
    <div className="grid min-h-screen lg:grid-cols-2">
      <div className="relative hidden flex-col justify-between overflow-hidden bg-navy-900 p-10 text-navy-50 lg:flex">
        <div aria-hidden className="pointer-events-none absolute -left-24 -top-32 h-[28rem] w-[28rem] rounded-full blur-3xl" style={{ background: 'radial-gradient(closest-side, color-mix(in oklab, var(--color-indigo-600) 32%, transparent), transparent)' }} />
        <Link to="/" className="relative"><Logo /></Link>
        <div className="relative max-w-md">
          <p className="text-3xl font-semibold leading-tight">“Where is my order?” answered in seconds — from real data, with sources.</p>
          <p className="mt-4 text-navy-200">Ten cooperating AI agents, one local model, zero cloud calls.</p>
        </div>
        <p className="relative text-xs text-navy-300">Demo environment · all orders and payments are fictional.</p>
      </div>
      <div className="flex items-center justify-center p-6">
        <div className="w-full max-w-sm">
          <Link to="/" className="mb-8 inline-block rounded-lg bg-navy-900 px-2 py-1 lg:hidden"><Logo /></Link>
          <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
          <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">{subtitle}</p>
          <div className="mt-8">{children}</div>
          <p className="mt-6 text-center text-sm text-slate-500 dark:text-slate-400">{footer}</p>
        </div>
      </div>
    </div>
  )
}

export function PasswordInput({ id, value, onChange, autoComplete }: { id: string; value: string; onChange: (v: string) => void; autoComplete: string }) {
  const [show, setShow] = useState(false)
  return (
    <div className="relative">
      <Input id={id} type={show ? 'text' : 'password'} value={value} onChange={(e) => onChange(e.target.value)} autoComplete={autoComplete} required className="pr-10" />
      <button type="button" onClick={() => setShow((s) => !s)} className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-1 text-slate-400 hover:text-slate-600" aria-label={show ? 'Hide password' : 'Show password'}>
        {show ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
      </button>
    </div>
  )
}

export function Login() {
  const { login } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const from = (location.state as { from?: string } | null)?.from

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setError(null)
    setLoading(true)
    try {
      const user = await login(email, password)
      toast.success(`Welcome back, ${user.full_name.split(' ')[0]}`)
      const home = homeFor(user.role)
      navigate(from && from.startsWith(home) ? from : home, { replace: true })
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setLoading(false)
    }
  }
  return (
    <AuthFrame title="Sign in" subtitle="Welcome back. Sign in to your support account." footer={<>New here? <Link to="/register" className="font-medium text-indigo-700 hover:underline dark:text-indigo-300">Create an account</Link></>}>
      <form onSubmit={submit} className="space-y-4" noValidate>
        {error && <div role="alert" className="rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700 ring-1 ring-rose-200 dark:bg-rose-500/10 dark:text-rose-300 dark:ring-rose-500/30">{error}</div>}
        <Field label="Email">{(id) => <Input id={id} type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" required />}</Field>
        <Field label="Password">{(id) => <PasswordInput id={id} value={password} onChange={setPassword} autoComplete="current-password" />}</Field>
        <div className="-mt-2 text-right">
          <Link to="/forgot-password" className="text-sm font-medium text-indigo-700 hover:underline dark:text-indigo-300">Forgot password?</Link>
        </div>
        <Button type="submit" className="w-full" loading={loading}>Sign in</Button>
      </form>
    </AuthFrame>
  )
}

export function passwordProblems(pw: string): string | null {
  if (pw.length < 10) return 'At least 10 characters'
  const classes = [/[a-z]/, /[A-Z]/, /\d/, /[^A-Za-z0-9]/].filter((r) => r.test(pw)).length
  if (classes < 3) return 'Use three of: lowercase, uppercase, number, symbol'
  return null
}

export function Register() {
  const { register } = useAuth()
  const navigate = useNavigate()
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const pwIssue = password ? passwordProblems(password) : null

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (passwordProblems(password)) return setError(passwordProblems(password))
    setError(null)
    setLoading(true)
    try {
      await register(name, email, password)
      toast.success('Account created', 'We added a few demo orders so you can try the assistant.')
      navigate('/app', { replace: true })
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setLoading(false)
    }
  }
  return (
    <AuthFrame title="Create your account" subtitle="Get instant help with orders, billing and products." footer={<>Already registered? <Link to="/login" className="font-medium text-indigo-700 hover:underline dark:text-indigo-300">Sign in</Link></>}>
      <form onSubmit={submit} className="space-y-4" noValidate>
        {error && <div role="alert" className="rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700 ring-1 ring-rose-200 dark:bg-rose-500/10 dark:text-rose-300 dark:ring-rose-500/30">{error}</div>}
        <Field label="Full name">{(id) => <Input id={id} value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" required minLength={2} />}</Field>
        <Field label="Email">{(id) => <Input id={id} type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" required />}</Field>
        <Field label="Password" hint="10+ characters with three of: lowercase, uppercase, number, symbol" error={pwIssue}>
          {(id) => <PasswordInput id={id} value={password} onChange={setPassword} autoComplete="new-password" />}
        </Field>
        <Button type="submit" className="w-full" loading={loading}>Create account</Button>
        <p className="text-xs text-slate-500 dark:text-slate-400">New accounts receive clearly labelled demo orders. No real purchases or payments exist in this app.</p>
      </form>
    </AuthFrame>
  )
}

export function ForgotPassword() {
  const [email, setEmail] = useState('')
  const [sent, setSent] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email.trim())) return setError('Enter a valid e-mail address.')
    setError(null)
    setLoading(true)
    try {
      const r = await api<{ message: string }>('/auth/forgot-password', { method: 'POST', body: { email: email.trim() } })
      setSent(r.message)
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setLoading(false)
    }
  }
  return (
    <AuthFrame title="Forgot your password?" subtitle="We'll send a one-time link to reset it." footer={<>Remembered it? <Link to="/login" className="font-medium text-indigo-700 hover:underline dark:text-indigo-300">Back to sign in</Link></>}>
      {sent ? (
        <div role="status" className="rounded-lg bg-slate-100 p-4 text-sm text-slate-700 dark:bg-navy-800 dark:text-slate-200">{sent}</div>
      ) : (
        <form onSubmit={submit} className="space-y-4" noValidate>
          {error && <div role="alert" className="rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700 ring-1 ring-rose-200 dark:bg-rose-500/10 dark:text-rose-300 dark:ring-rose-500/30">{error}</div>}
          <Field label="Email">{(id) => <Input id={id} type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" required />}</Field>
          <Button type="submit" className="w-full" loading={loading}>Send reset link</Button>
        </form>
      )}
    </AuthFrame>
  )
}

export function ResetPassword() {
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const token = params.get('token') ?? ''
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const issue = password ? passwordProblems(password) : null
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (passwordProblems(password)) return setError(passwordProblems(password))
    if (password !== confirm) return setError('The two passwords do not match.')
    setError(null)
    setLoading(true)
    try {
      await api('/auth/reset-password', { method: 'POST', body: { token, new_password: password } })
      toast.success('Password changed', 'Sign in with your new password.')
      navigate('/login', { replace: true })
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setLoading(false)
    }
  }
  return (
    <AuthFrame title="Choose a new password" subtitle="Reset links work once and expire after 30 minutes." footer={<Link to="/forgot-password" className="font-medium text-indigo-700 hover:underline dark:text-indigo-300">Request a new link</Link>}>
      {!token ? (
        <div role="alert" className="rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700 dark:bg-rose-500/10 dark:text-rose-300">This reset link is incomplete. Request a new one.</div>
      ) : (
        <form onSubmit={submit} className="space-y-4" noValidate>
          {error && <div role="alert" className="rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700 ring-1 ring-rose-200 dark:bg-rose-500/10 dark:text-rose-300 dark:ring-rose-500/30">{error}</div>}
          <Field label="New password" hint="10+ characters with three of: lowercase, uppercase, number, symbol" error={issue}>
            {(id) => <PasswordInput id={id} value={password} onChange={setPassword} autoComplete="new-password" />}
          </Field>
          <Field label="Confirm new password">{(id) => <PasswordInput id={id} value={confirm} onChange={setConfirm} autoComplete="new-password" />}</Field>
          <Button type="submit" className="w-full" loading={loading}>Save new password</Button>
        </form>
      )}
    </AuthFrame>
  )
}

export function NotFound() {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center p-6 text-center">
      <p className="text-6xl font-semibold text-indigo-700">404</p>
      <h1 className="mt-4 text-xl font-semibold">Page not found</h1>
      <p className="mt-2 text-sm text-slate-500">The page you’re looking for doesn’t exist or you don’t have access to it.</p>
      <Link to="/" className="mt-6 inline-flex h-10 items-center rounded-lg bg-indigo-600 px-4 text-sm font-medium text-on-accent hover:bg-indigo-500">Back home</Link>
    </div>
  )
}

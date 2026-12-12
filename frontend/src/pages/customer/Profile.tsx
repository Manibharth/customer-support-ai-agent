import { useState, type FormEvent } from 'react'
import { KeyRound, UserRound } from 'lucide-react'
import { PageHeader } from '../../components/ui/data'
import { Badge, Button, Card, CardHeader, Field, Input } from '../../components/ui/primitives'
import { useAuth } from '../../hooks/useAuth'
import { api, errorMessage } from '../../services/api'
import { useAuthStore } from '../../stores/auth'
import { toast } from '../../stores/ui'
import type { User } from '../../types/api'
import { formatDate } from '../../utils/format'
import { PasswordInput, passwordProblems } from '../public/Auth'
import { NotificationPrefs } from '../../components/NotificationPrefs'

export default function Profile() {
  const user = useAuthStore((s) => s.user)!
  const setUser = useAuthStore((s) => s.setUser)
  const { logout } = useAuth()
  const c = user.customer
  const [form, setForm] = useState({
    full_name: user.full_name, phone: c?.phone ?? '', company: c?.company ?? '', address_line: c?.address_line ?? '', city: c?.city ?? '', country: c?.country ?? '',
  })
  const [saving, setSaving] = useState(false)
  const [pw, setPw] = useState({ current: '', next: '', confirm: '' })
  const [pwSaving, setPwSaving] = useState(false)
  const pwIssue = pw.next ? passwordProblems(pw.next) : null

  const save = async (e: FormEvent) => {
    e.preventDefault()
    setSaving(true)
    try {
      const u = await api<User>('/auth/me', { method: 'PATCH', body: form })
      setUser(u)
      toast.success('Profile saved')
    } catch (err) {
      toast.error('Could not save profile', errorMessage(err))
    } finally {
      setSaving(false)
    }
  }
  const changePw = async (e: FormEvent) => {
    e.preventDefault()
    if (pwIssue) return toast.error('Password too weak', pwIssue)
    if (pw.next !== pw.confirm) return toast.error('Passwords do not match')
    setPwSaving(true)
    try {
      await api('/auth/change-password', { method: 'POST', body: { current_password: pw.current, new_password: pw.next } })
      toast.success('Password changed', 'Please sign in again.')
      await logout()
    } catch (err) {
      toast.error('Password not changed', errorMessage(err))
    } finally {
      setPwSaving(false)
    }
  }
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) => setForm((f) => ({ ...f, [k]: e.target.value }))

  return (
    <div className="mx-auto max-w-4xl">
      <PageHeader title="Profile settings" description="Manage your personal details and security." />
      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="p-6 text-center lg:col-span-1">
          <span className="mx-auto flex h-16 w-16 items-center justify-center rounded-full bg-navy-900 text-indigo-300 dark:bg-navy-700"><UserRound className="h-8 w-8" /></span>
          <p className="mt-3 font-semibold">{user.full_name}</p>
          <p className="text-sm text-slate-500">{user.email}</p>
          {c && <div className="mt-3 flex flex-wrap justify-center gap-2"><Badge tone="indigo">{c.customer_number}</Badge><Badge tone="violet" className="capitalize">{c.tier}</Badge></div>}
          <p className="mt-4 text-xs text-slate-500">Member since {formatDate(user.created_at)}</p>
        </Card>
        <div className="space-y-6 lg:col-span-2">
          <Card>
            <CardHeader title="Personal details" description="Your e-mail is your login and can only be changed by support." />
            <form onSubmit={save} className="grid gap-4 p-6 sm:grid-cols-2">
              <Field label="Full name">{(id) => <Input id={id} value={form.full_name} onChange={set('full_name')} required minLength={2} />}</Field>
              <Field label="Phone">{(id) => <Input id={id} value={form.phone} onChange={set('phone')} inputMode="tel" />}</Field>
              {c && <>
                <Field label="Company">{(id) => <Input id={id} value={form.company} onChange={set('company')} />}</Field>
                <Field label="Address">{(id) => <Input id={id} value={form.address_line} onChange={set('address_line')} />}</Field>
                <Field label="City">{(id) => <Input id={id} value={form.city} onChange={set('city')} />}</Field>
                <Field label="Country">{(id) => <Input id={id} value={form.country} onChange={set('country')} />}</Field>
              </>}
              <div className="sm:col-span-2 flex justify-end"><Button type="submit" loading={saving}>Save changes</Button></div>
            </form>
          </Card>
          <Card>
            <CardHeader title={<span className="flex items-center gap-2"><KeyRound className="h-4 w-4" /> Security</span>} description="Changing your password signs you out everywhere." />
            <form onSubmit={changePw} className="grid gap-4 p-6 sm:grid-cols-3">
              <Field label="Current password">{(id) => <PasswordInput id={id} autoComplete="current-password" value={pw.current} onChange={(v) => setPw({ ...pw, current: v })} />}</Field>
              <Field label="New password" error={pwIssue}>{(id) => <PasswordInput id={id} autoComplete="new-password" value={pw.next} onChange={(v) => setPw({ ...pw, next: v })} />}</Field>
              <Field label="Confirm new password">{(id) => <PasswordInput id={id} autoComplete="new-password" value={pw.confirm} onChange={(v) => setPw({ ...pw, confirm: v })} />}</Field>
              <div className="sm:col-span-3 flex justify-end"><Button type="submit" loading={pwSaving} disabled={!pw.current || !pw.next}>Change password</Button></div>
            </form>
          </Card>
          <NotificationPrefs />
        </div>
      </div>
    </div>
  )
}

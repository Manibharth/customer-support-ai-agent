import { Navigate, Outlet, useLocation } from 'react-router'
import {
  BarChart3, BookOpen, Bot, Cpu, FileClock, Gauge, Headset, Home, Inbox, KeyRound, LifeBuoy, MessageSquare, MessagesSquare,
  Package, ReceiptText, RotateCcw, Settings, ShieldCheck, Ticket, UserCircle, Users,
} from 'lucide-react'
import { AppShell, type NavGroup } from '../components/layout/AppShell'
import { Spinner } from '../components/ui/primitives'
import { homeFor } from '../hooks/useAuth'
import { useAuthStore } from '../stores/auth'

export function FullPageLoader() {
  return (
    <div className="flex min-h-screen items-center justify-center">
      <Spinner className="h-8 w-8" />
    </div>
  )
}

export function RequireRole({ roles }: { roles: string[] }) {
  const { status, user } = useAuthStore()
  const location = useLocation()
  if (status === 'loading') return <FullPageLoader />
  if (status !== 'authenticated' || !user) return <Navigate to="/login" replace state={{ from: location.pathname }} />
  if (!roles.includes(user.role)) return <Navigate to={homeFor(user.role)} replace />
  return <Outlet />
}

export function GuestOnly() {
  const { status, user } = useAuthStore()
  if (status === 'loading') return <FullPageLoader />
  if (status === 'authenticated' && user) return <Navigate to={homeFor(user.role)} replace />
  return <Outlet />
}

const customerNav: NavGroup[] = [
  {
    items: [
      { to: '/app', label: 'Dashboard', icon: Home, end: true },
      { to: '/app/chat', label: 'AI Support Chat', icon: MessageSquare },
      { to: '/app/conversations', label: 'Conversation History', icon: MessagesSquare },
    ],
  },
  {
    label: 'Support',
    items: [
      { to: '/app/tickets', label: 'My Tickets', icon: Ticket },
      { to: '/app/orders', label: 'Orders', icon: Package },
      { to: '/app/refunds', label: 'Refunds', icon: RotateCcw },
      { to: '/app/help', label: 'Knowledge Base', icon: BookOpen },
    ],
  },
  { label: 'Account', items: [{ to: '/app/profile', label: 'Profile Settings', icon: UserCircle }] },
]

const adminNav: NavGroup[] = [
  {
    items: [
      { to: '/admin', label: 'Overview', icon: Gauge, end: true },
      { to: '/admin/inbox', label: 'Human Support Inbox', icon: Inbox },
      { to: '/admin/conversations', label: 'Live Conversations', icon: Headset },
      { to: '/admin/tickets', label: 'Tickets', icon: Ticket },
    ],
  },
  {
    label: 'Customers & Commerce',
    items: [
      { to: '/admin/customers', label: 'Customers', icon: Users },
      { to: '/admin/orders', label: 'Orders', icon: Package },
      { to: '/admin/refunds', label: 'Refunds', icon: ReceiptText },
    ],
  },
  {
    label: 'AI & Knowledge',
    items: [
      { to: '/admin/knowledge', label: 'Knowledge Base', icon: BookOpen },
      { to: '/admin/agents', label: 'AI Agents', icon: Bot },
      { to: '/admin/models', label: 'AI Model', icon: Cpu },
      { to: '/admin/analytics', label: 'Analytics & Reports', icon: BarChart3 },
    ],
  },
  {
    label: 'System',
    items: [
      { to: '/admin/users', label: 'Users & Roles', icon: ShieldCheck, roles: ['admin'] },
      { to: '/admin/api-keys', label: 'API Keys', icon: KeyRound, roles: ['admin'] },
      { to: '/admin/logs', label: 'System Logs', icon: FileClock, roles: ['admin'] },
      { to: '/admin/settings', label: 'Settings', icon: Settings, roles: ['admin'] },
    ],
  },
]

function HelpFooter() {
  return (
    <a href="/docs" target="_blank" rel="noopener noreferrer"
      className="flex items-center gap-2 rounded-lg px-3 py-2 text-xs text-navy-300 hover:bg-navy-800 hover:text-white">
      <LifeBuoy className="h-4 w-4" /> API documentation
    </a>
  )
}

export function CustomerLayout() {
  return <AppShell groups={customerNav} />
}

export function AdminLayout() {
  return <AppShell groups={adminNav} footer={<HelpFooter />} />
}

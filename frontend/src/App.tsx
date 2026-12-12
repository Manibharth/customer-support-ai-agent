import { lazy, Suspense, useEffect, type ReactNode } from 'react'
import { createBrowserRouter, Navigate, RouterProvider, useParams } from 'react-router'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { Toaster } from './components/ui/overlay'
import { AdminLayout, CustomerLayout, FullPageLoader, GuestOnly, RequireRole } from './layouts/layouts'
import Landing from './pages/public/Landing'
import { ForgotPassword, Login, NotFound, Register, ResetPassword } from './pages/public/Auth'
import { api, ApiError, refreshSession } from './services/api'
import { useAuthStore } from './stores/auth'
import { useUIStore } from './stores/ui'
import { Spinner } from './components/ui/primitives'

// eslint-disable-next-line @typescript-eslint/no-explicit-any
const lazyNamed = <T extends Record<string, unknown>>(loader: () => Promise<T>, name: keyof T) =>
  lazy(() => loader().then((m) => ({ default: m[name] as React.ComponentType<any> })))

// Customer pages
const CustomerDashboard = lazy(() => import('./pages/customer/Dashboard'))
const Chat = lazy(() => import('./pages/customer/Chat'))
const Conversations = lazy(() => import('./pages/customer/Conversations'))
const Tickets = lazy(() => import('./pages/customer/Tickets'))
const NewTicket = lazyNamed(() => import('./pages/customer/Tickets'), 'NewTicket')
const TicketDetailPage = lazyNamed(() => import('./pages/customer/Tickets'), 'TicketDetailPage')
const Orders = lazy(() => import('./pages/customer/Orders'))
const OrderDetail = lazyNamed(() => import('./pages/customer/Orders'), 'OrderDetail')
const Refunds = lazy(() => import('./pages/customer/Refunds'))
const Help = lazy(() => import('./pages/customer/Help'))
const HelpArticle = lazyNamed(() => import('./pages/customer/Help'), 'HelpArticle')
const Profile = lazy(() => import('./pages/customer/Profile'))
// Admin pages
const Overview = lazy(() => import('./pages/admin/Overview'))
const Inbox = lazyNamed(() => import('./pages/admin/Support'), 'Inbox')
const LiveConversations = lazyNamed(() => import('./pages/admin/Support'), 'LiveConversations')
const ConversationDetail = lazyNamed(() => import('./pages/admin/Support'), 'ConversationDetail')
const AdminTickets = lazyNamed(() => import('./pages/admin/Support'), 'AdminTickets')
const Customers = lazyNamed(() => import('./pages/admin/Customers'), 'Customers')
const CustomerDetail = lazyNamed(() => import('./pages/admin/Customers'), 'CustomerDetail')
const AdminOrders = lazyNamed(() => import('./pages/admin/Commerce'), 'AdminOrders')
const AdminRefunds = lazyNamed(() => import('./pages/admin/Commerce'), 'AdminRefunds')
const Knowledge = lazy(() => import('./pages/admin/Knowledge'))
const Agents = lazyNamed(() => import('./pages/admin/AI'), 'Agents')
const Models = lazyNamed(() => import('./pages/admin/AI'), 'Models')
const Analytics = lazy(() => import('./pages/admin/Analytics'))
const Users = lazyNamed(() => import('./pages/admin/System'), 'Users')
const Logs = lazyNamed(() => import('./pages/admin/System'), 'Logs')
const AppSettings = lazyNamed(() => import('./pages/admin/System'), 'AppSettings')
const ApiKeys = lazy(() => import('./pages/admin/ApiKeys'))

function Page({ children }: { children: ReactNode }) {
  return <Suspense fallback={<div className="flex justify-center py-24"><Spinner className="h-7 w-7" /></div>}>{children}</Suspense>
}

function AdminTicketDetail() {
  const { id } = useParams()
  return <TicketDetailPage key={id} admin />
}

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 15_000,
      refetchOnWindowFocus: false,
      retry: (count, err) => !(err instanceof ApiError && err.status < 500) && count < 2,
    },
  },
})

const router = createBrowserRouter([
  { path: '/', element: <Landing /> },
  {
    element: <GuestOnly />,
    children: [
      { path: '/login', element: <Login /> },
      { path: '/register', element: <Register /> },
      { path: '/forgot-password', element: <ForgotPassword /> },
    ],
  },
  { path: '/reset-password', element: <ResetPassword /> },
  {
    element: <RequireRole roles={['customer']} />,
    children: [{
      path: '/app',
      element: <CustomerLayout />,
      children: [
        { index: true, element: <Page><CustomerDashboard /></Page> },
        { path: 'chat/:id?', element: <Page><Chat /></Page> },
        { path: 'conversations', element: <Page><Conversations /></Page> },
        { path: 'tickets', element: <Page><Tickets /></Page> },
        { path: 'tickets/new', element: <Page><NewTicket /></Page> },
        { path: 'tickets/:id', element: <Page><TicketDetailPage /></Page> },
        { path: 'orders', element: <Page><Orders /></Page> },
        { path: 'orders/:id', element: <Page><OrderDetail /></Page> },
        { path: 'refunds', element: <Page><Refunds /></Page> },
        { path: 'help', element: <Page><Help /></Page> },
        { path: 'help/:id', element: <Page><HelpArticle /></Page> },
        { path: 'profile', element: <Page><Profile /></Page> },
      ],
    }],
  },
  {
    element: <RequireRole roles={['agent', 'admin']} />,
    children: [{
      path: '/admin',
      element: <AdminLayout />,
      children: [
        { index: true, element: <Page><Overview /></Page> },
        { path: 'inbox', element: <Page><Inbox /></Page> },
        { path: 'conversations', element: <Page><LiveConversations /></Page> },
        { path: 'conversations/:id', element: <Page><ConversationDetail /></Page> },
        { path: 'tickets', element: <Page><AdminTickets /></Page> },
        { path: 'tickets/:id', element: <Page><AdminTicketDetail /></Page> },
        { path: 'customers', element: <Page><Customers /></Page> },
        { path: 'customers/:id', element: <Page><CustomerDetail /></Page> },
        { path: 'orders', element: <Page><AdminOrders /></Page> },
        { path: 'refunds', element: <Page><AdminRefunds /></Page> },
        { path: 'knowledge', element: <Page><Knowledge /></Page> },
        { path: 'agents', element: <Page><Agents /></Page> },
        { path: 'models', element: <Page><Models /></Page> },
        { path: 'analytics', element: <Page><Analytics /></Page> },
        { path: 'account', element: <Page><Profile /></Page> },
        {
          element: <RequireRole roles={['admin']} />,
          children: [
            { path: 'users', element: <Page><Users /></Page> },
            { path: 'api-keys', element: <Page><ApiKeys /></Page> },
            { path: 'logs', element: <Page><Logs /></Page> },
            { path: 'settings', element: <Page><AppSettings /></Page> },
          ],
        },
      ],
    }],
  },
  { path: '/dashboard', element: <Navigate to="/app" replace /> },
  { path: '*', element: <NotFound /> },
])

export default function App() {
  const status = useAuthStore((s) => s.status)
  useEffect(() => {
    // Restore the session from the httpOnly refresh cookie (access tokens are memory-only).
    refreshSession().then((ok) => {
      if (!ok) useAuthStore.getState().clear()
    })
    // Site-wide colour palette chosen by an administrator (cached locally to avoid a flash).
    api<{ brand_palette: string }>('/branding')
      .then((d) => useUIStore.getState().setBrand(d.brand_palette))
      .catch(() => undefined)
  }, [])
  return (
    <QueryClientProvider client={queryClient}>
      {status === 'loading' ? <FullPageLoader /> : <RouterProvider router={router} />}
      <Toaster />
    </QueryClientProvider>
  )
}

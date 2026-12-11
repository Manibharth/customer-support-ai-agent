import { useEffect, type ComponentType } from 'react'
import { NavLink, Outlet, useLocation } from 'react-router'
import { ChevronsLeft, ChevronsRight, X } from 'lucide-react'
import { useUIStore } from '../../stores/ui'
import { useAuthStore } from '../../stores/auth'
import { cn } from '../../utils/format'
import { Topbar } from './Topbar'
import { AIStatusBanner } from './AIStatusBanner'

export interface NavItem {
  to: string
  label: string
  icon: ComponentType<{ className?: string }>
  end?: boolean
  roles?: string[]
}
export interface NavGroup {
  label?: string
  items: NavItem[]
}

export function Logo({ collapsed }: { collapsed?: boolean }) {
  return (
    <div className="flex items-center gap-2.5">
      <svg viewBox="0 0 32 32" className="h-8 w-8 shrink-0" aria-hidden>
        <rect width="32" height="32" rx="8" className="fill-indigo-600" />
        <path d="M9 11.5a3.5 3.5 0 0 1 3.5-3.5h7a3.5 3.5 0 0 1 3.5 3.5v5a3.5 3.5 0 0 1-3.5 3.5H15l-4 3.5V20h-.5A1.5 1.5 0 0 1 9 18.5z" className="fill-on-accent" />
        <circle cx="13.5" cy="14" r="1.3" className="fill-indigo-600" />
        <circle cx="18.5" cy="14" r="1.3" className="fill-indigo-600" />
      </svg>
      {!collapsed && (
        <div className="leading-tight">
          <p className="text-sm font-semibold text-navy-50">Lumora Support</p>
          <p className="text-[11px] text-navy-300">AI service desk</p>
        </div>
      )}
    </div>
  )
}

function SidebarContent({ groups, collapsed, onNavigate }: { groups: NavGroup[]; collapsed: boolean; onNavigate?: () => void }) {
  const role = useAuthStore((s) => s.user?.role)
  return (
    <nav className="flex-1 space-y-6 overflow-y-auto px-3 py-4" style={{ scrollbarWidth: 'thin', scrollbarColor: 'var(--color-navy-700) transparent' }} aria-label="Main navigation">
      {groups.map((g, gi) => {
        const items = g.items.filter((i) => !i.roles || (role && i.roles.includes(role)))
        if (!items.length) return null
        return (
          <div key={gi}>
            {g.label && !collapsed && <p className="mb-2 px-3 text-[11px] font-semibold uppercase tracking-wider text-navy-400">{g.label}</p>}
            <ul className="space-y-0.5">
              {items.map((item) => (
                <li key={item.to}>
                  <NavLink
                    to={item.to}
                    end={item.end}
                    onClick={onNavigate}
                    title={collapsed ? item.label : undefined}
                    className={({ isActive }) => cn(
                      'group flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors',
                      isActive ? 'bg-indigo-600 text-on-accent shadow-sm' : 'text-navy-200 hover:bg-navy-800 hover:text-navy-50',
                      collapsed && 'justify-center px-2',
                    )}
                  >
                    <item.icon className="h-[18px] w-[18px] shrink-0" />
                    {!collapsed && <span className="truncate">{item.label}</span>}
                  </NavLink>
                </li>
              ))}
            </ul>
          </div>
        )
      })}
    </nav>
  )
}

export function AppShell({ groups, footer }: { groups: NavGroup[]; footer?: React.ReactNode }) {
  const { sidebarCollapsed, toggleSidebar, mobileNavOpen, setMobileNav } = useUIStore()
  const location = useLocation()
  useEffect(() => setMobileNav(false), [location.pathname, setMobileNav])
  return (
    <div className="min-h-screen">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-[70] focus:rounded-lg focus:bg-white focus:px-4 focus:py-2 focus:shadow">Skip to content</a>
      {/* Desktop sidebar */}
      <aside className={cn('fixed inset-y-0 left-0 z-40 hidden flex-col bg-navy-900 transition-[width] duration-200 lg:flex dark:bg-navy-950 dark:ring-1 dark:ring-navy-800', sidebarCollapsed ? 'w-[72px]' : 'w-64')}>
        <div className={cn('flex h-16 items-center border-b border-navy-800 px-4', sidebarCollapsed && 'justify-center px-2')}>
          <Logo collapsed={sidebarCollapsed} />
        </div>
        <SidebarContent groups={groups} collapsed={sidebarCollapsed} />
        {footer && !sidebarCollapsed && <div className="border-t border-navy-800 p-3">{footer}</div>}
        <button onClick={toggleSidebar} className="flex items-center justify-center gap-2 border-t border-navy-800 py-3 text-xs text-navy-300 hover:text-navy-50" aria-label={sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}>
          {sidebarCollapsed ? <ChevronsRight className="h-4 w-4" /> : <><ChevronsLeft className="h-4 w-4" /> Collapse</>}
        </button>
      </aside>
      {/* Mobile drawer */}
      {mobileNavOpen && (
        <div className="fixed inset-0 z-50 lg:hidden" role="dialog" aria-modal="true" aria-label="Navigation">
          <div className="absolute inset-0 bg-navy-950/60" onClick={() => setMobileNav(false)} />
          <aside className="absolute inset-y-0 left-0 flex w-72 animate-slide-up flex-col bg-navy-900">
            <div className="flex h-16 items-center justify-between border-b border-navy-800 px-4">
              <Logo />
              <button onClick={() => setMobileNav(false)} className="rounded-md p-1 text-navy-300 hover:text-navy-50" aria-label="Close navigation"><X className="h-5 w-5" /></button>
            </div>
            <SidebarContent groups={groups} collapsed={false} onNavigate={() => setMobileNav(false)} />
            {footer && <div className="border-t border-navy-800 p-3">{footer}</div>}
          </aside>
        </div>
      )}
      <div className={cn('flex min-h-screen flex-col transition-[padding] duration-200', sidebarCollapsed ? 'lg:pl-[72px]' : 'lg:pl-64')}>
        <Topbar />
        <AIStatusBanner />
        <main id="main" className="flex-1 px-4 py-6 lg:px-8">
          <Outlet />
        </main>
      </div>
    </div>
  )
}

import { create } from 'zustand'
import { DEFAULT_PALETTE, PALETTES } from '../styles/palettes'

export type Theme = 'light' | 'dark'
export interface Toast {
  id: number
  kind: 'success' | 'error' | 'info'
  title: string
  description?: string
}

function readStorage(key: string): string | null {
  try {
    return localStorage.getItem(key)
  } catch {
    return null
  }
}
function writeStorage(key: string, value: string) {
  try {
    localStorage.setItem(key, value)
  } catch {
    /* storage unavailable (private mode) */
  }
}

const initialTheme: Theme =
  typeof document !== 'undefined' && document.documentElement.classList.contains('dark') ? 'dark' : 'light'

const initialBrand: string =
  (typeof document !== 'undefined' && document.documentElement.dataset.brand) || DEFAULT_PALETTE

interface UIState {
  theme: Theme
  brand: string
  /** Apply a palette from the colour-combos guide (persist=true caches it to avoid a flash on next load). */
  setBrand: (id: string, persist?: boolean) => void
  sidebarCollapsed: boolean
  mobileNavOpen: boolean
  toasts: Toast[]
  toggleTheme: () => void
  toggleSidebar: () => void
  setMobileNav: (open: boolean) => void
  toast: (t: Omit<Toast, 'id'>) => void
  dismiss: (id: number) => void
}

let nextId = 1

export const useUIStore = create<UIState>((set, get) => ({
  theme: initialTheme,
  brand: initialBrand,
  setBrand: (id, persist = true) => {
    const valid = PALETTES.some((p) => p.id === id) ? id : DEFAULT_PALETTE
    document.documentElement.dataset.brand = valid
    if (persist) writeStorage('brand', valid)
    set({ brand: valid })
  },
  sidebarCollapsed: readStorage('sidebar') === 'collapsed',
  mobileNavOpen: false,
  toasts: [],
  toggleTheme: () => {
    const theme: Theme = get().theme === 'dark' ? 'light' : 'dark'
    document.documentElement.classList.toggle('dark', theme === 'dark')
    writeStorage('theme', theme)
    set({ theme })
  },
  toggleSidebar: () => {
    const collapsed = !get().sidebarCollapsed
    writeStorage('sidebar', collapsed ? 'collapsed' : 'expanded')
    set({ sidebarCollapsed: collapsed })
  },
  setMobileNav: (open) => set({ mobileNavOpen: open }),
  toast: (t) => {
    const id = nextId++
    set({ toasts: [...get().toasts, { ...t, id }] })
    setTimeout(() => get().dismiss(id), t.kind === 'error' ? 7000 : 4000)
  },
  dismiss: (id) => set({ toasts: get().toasts.filter((x) => x.id !== id) }),
}))

export const toast = {
  success: (title: string, description?: string) => useUIStore.getState().toast({ kind: 'success', title, description }),
  error: (title: string, description?: string) => useUIStore.getState().toast({ kind: 'error', title, description }),
  info: (title: string, description?: string) => useUIStore.getState().toast({ kind: 'info', title, description }),
}

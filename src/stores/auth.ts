import { create } from 'zustand'
import type { User } from '../types/api'

/**
 * The access token lives only in memory (never localStorage) to limit XSS impact.
 * The refresh token is an httpOnly SameSite=Strict cookie the JS cannot read.
 */
interface AuthState {
  user: User | null
  accessToken: string | null
  status: 'loading' | 'authenticated' | 'anonymous'
  setSession: (token: string, user: User) => void
  setUser: (user: User) => void
  clear: () => void
}

export const useAuthStore = create<AuthState>((set) => ({
  user: null,
  accessToken: null,
  status: 'loading',
  setSession: (accessToken, user) => set({ accessToken, user, status: 'authenticated' }),
  setUser: (user) => set({ user }),
  clear: () => set({ accessToken: null, user: null, status: 'anonymous' }),
}))

export const isStaff = (u: User | null | undefined) => !!u && (u.role === 'agent' || u.role === 'admin')

import { useCallback } from 'react'
import { useNavigate } from 'react-router'
import { useQueryClient } from '@tanstack/react-query'
import { api } from '../services/api'
import { useAuthStore } from '../stores/auth'
import type { TokenResponse } from '../types/api'

export function useAuth() {
  const { user, status, setSession, clear } = useAuthStore()
  const navigate = useNavigate()
  const qc = useQueryClient()

  const login = useCallback(async (email: string, password: string) => {
    const data = await api<TokenResponse>('/auth/login', { method: 'POST', body: { email, password } })
    qc.clear()
    setSession(data.access_token, data.user)
    return data.user
  }, [qc, setSession])

  const register = useCallback(async (full_name: string, email: string, password: string) => {
    const data = await api<TokenResponse>('/auth/register', { method: 'POST', body: { full_name, email, password } })
    qc.clear()
    setSession(data.access_token, data.user)
    return data.user
  }, [qc, setSession])

  const logout = useCallback(async () => {
    try {
      await api('/auth/logout', { method: 'POST' })
    } catch {
      /* already logged out */
    }
    clear()
    qc.clear()
    navigate('/login')
  }, [clear, navigate, qc])

  return { user, status, login, register, logout }
}

export function homeFor(role?: string) {
  return role === 'customer' ? '/app' : '/admin'
}

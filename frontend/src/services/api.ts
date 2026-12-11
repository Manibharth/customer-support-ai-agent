import { useAuthStore } from '../stores/auth'
import type { TokenResponse } from '../types/api'

export const API_BASE = '/api/v1'

export class ApiError extends Error {
  status: number
  code: string
  details?: unknown
  constructor(status: number, code: string, message: string, details?: unknown) {
    super(message)
    this.status = status
    this.code = code
    this.details = details
  }
}

export function getCookie(name: string): string | null {
  const match = document.cookie.split('; ').find((c) => c.startsWith(`${name}=`))
  return match ? decodeURIComponent(match.split('=').slice(1).join('=')) : null
}

type Query = Record<string, string | number | boolean | null | undefined>

export function buildQuery(q?: Query): string {
  if (!q) return ''
  const p = new URLSearchParams()
  for (const [k, v] of Object.entries(q)) if (v !== undefined && v !== null && v !== '') p.set(k, String(v))
  const s = p.toString()
  return s ? `?${s}` : ''
}

async function parseError(res: Response): Promise<ApiError> {
  let code = 'http_error'
  let message = res.statusText || 'Request failed'
  let details: unknown
  try {
    const body = await res.json()
    if (body?.error) {
      code = body.error.code ?? code
      message = body.error.message ?? message
      details = body.error.details
      if (Array.isArray(details) && code === 'validation_error') {
        message = (details as { field: string; message: string }[])
          .map((d) => (d.field ? `${d.field}: ${d.message}` : d.message))
          .join('; ')
      }
    }
  } catch {
    /* non-JSON error */
  }
  return new ApiError(res.status, code, message, details)
}

let refreshPromise: Promise<boolean> | null = null
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms))

/**
 * Single-flight refresh using the httpOnly cookie + double-submit CSRF token.
 * Only a definite rejection (401/403) ends the session; temporary problems (rate limit, server
 * restart, network blip) are retried so the user isn't logged out by accident.
 */
export function refreshSession(): Promise<boolean> {
  if (!refreshPromise) {
    refreshPromise = (async () => {
      try {
        for (let attempt = 0; attempt < 4; attempt++) {
          const csrf = getCookie('csrf_token')
          if (!csrf) return false
          let res: Response | null = null
          try {
            res = await fetch(`${API_BASE}/auth/refresh`, {
              method: 'POST',
              credentials: 'same-origin',
              headers: { 'X-CSRF-Token': csrf },
            })
          } catch {
            res = null // network error: retry
          }
          if (res?.ok) {
            const data = (await res.json()) as TokenResponse
            useAuthStore.getState().setSession(data.access_token, data.user)
            return true
          }
          if (res && (res.status === 401 || res.status === 403)) return false
          const retryAfter = Number(res?.headers.get('Retry-After') ?? 0)
          await sleep(Math.min(Math.max(retryAfter * 1000, 500 * 2 ** attempt), 4000))
        }
        return false
      } finally {
        setTimeout(() => (refreshPromise = null), 0)
      }
    })()
  }
  return refreshPromise
}

export interface RequestOptions {
  method?: string
  body?: unknown
  query?: Query
  form?: FormData
  signal?: AbortSignal
  raw?: boolean
}

const NO_RETRY = ['/auth/login', '/auth/register', '/auth/refresh', '/auth/logout']

export async function apiFetch(path: string, opts: RequestOptions = {}, retried = false): Promise<Response> {
  const token = useAuthStore.getState().accessToken
  const headers: Record<string, string> = {}
  if (token) headers.Authorization = `Bearer ${token}`
  let body: BodyInit | undefined
  if (opts.form) body = opts.form
  else if (opts.body !== undefined) {
    headers['Content-Type'] = 'application/json'
    body = JSON.stringify(opts.body)
  }
  if (path.startsWith('/auth/')) {
    const csrf = getCookie('csrf_token')
    if (csrf) headers['X-CSRF-Token'] = csrf
  }
  const res = await fetch(`${API_BASE}${path}${buildQuery(opts.query)}`, {
    method: opts.method ?? (body ? 'POST' : 'GET'),
    headers,
    body,
    signal: opts.signal,
    credentials: 'same-origin',
  })
  if (res.status === 401 && !retried && !NO_RETRY.some((p) => path.startsWith(p))) {
    if (await refreshSession()) return apiFetch(path, opts, true)
    useAuthStore.getState().clear()
  }
  if (!res.ok) throw await parseError(res)
  return res
}

export async function api<T = unknown>(path: string, opts: RequestOptions = {}): Promise<T> {
  const res = await apiFetch(path, opts)
  if (res.status === 204) return undefined as T
  return (await res.json()) as T
}

export async function downloadFile(path: string, query?: Query, fallbackName = 'export.csv') {
  const res = await apiFetch(path, { query })
  const blob = await res.blob()
  const cd = res.headers.get('content-disposition') ?? ''
  const name = /filename="([^"]+)"/.exec(cd)?.[1] ?? fallbackName
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = name
  document.body.appendChild(a)
  a.click()
  a.remove()
  URL.revokeObjectURL(url)
}

export function errorMessage(err: unknown): string {
  if (err instanceof ApiError) return err.message
  if (err instanceof Error) return err.message
  return 'Something went wrong'
}

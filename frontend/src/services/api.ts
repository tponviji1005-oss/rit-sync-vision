// Thin fetch client: bearer token, JSON, typed errors. Pages never call fetch directly.

const TOKEN_KEY = 'rit-sync-vision.token'

// Empty base = same origin; the Vite dev server proxies /api to the backend.
const BASE_URL = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? ''

export class ApiError extends Error {
  status: number
  offline: boolean

  constructor(message: string, status: number, offline = false) {
    super(message)
    this.status = status
    this.offline = offline
  }
}

export const tokenStore = {
  get(): string | null {
    return sessionStorage.getItem(TOKEN_KEY) ?? localStorage.getItem(TOKEN_KEY)
  },
  set(token: string, remember: boolean) {
    tokenStore.clear()
    ;(remember ? localStorage : sessionStorage).setItem(TOKEN_KEY, token)
  },
  clear() {
    sessionStorage.removeItem(TOKEN_KEY)
    localStorage.removeItem(TOKEN_KEY)
  },
}

let onUnauthorized: (() => void) | null = null

export function setUnauthorizedHandler(handler: (() => void) | null) {
  onUnauthorized = handler
}

function detailText(detail: unknown): string {
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    return detail
      .map((d) => (typeof d === 'object' && d && 'msg' in d ? String((d as { msg: unknown }).msg) : String(d)))
      .join('; ')
  }
  if (detail && typeof detail === 'object' && 'message' in detail) {
    return String((detail as { message: unknown }).message)
  }
  return 'Request failed'
}

type RequestOptions = {
  method?: string
  body?: unknown
  form?: FormData
  raw?: boolean
}

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = {}
  const token = tokenStore.get()
  if (token) headers.Authorization = `Bearer ${token}`
  let body: BodyInit | undefined
  if (options.form) {
    body = options.form
  } else if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json'
    body = JSON.stringify(options.body)
  }

  let response: Response
  try {
    response = await fetch(`${BASE_URL}${path}`, { method: options.method ?? 'GET', headers, body })
  } catch {
    throw new ApiError('The server cannot be reached. Check your connection.', 0, true)
  }

  if (response.status === 401 && token) {
    tokenStore.clear()
    onUnauthorized?.()
  }
  if (!response.ok) {
    let message = `Request failed (${response.status})`
    try {
      message = detailText((await response.json()).detail)
    } catch {
      // body was not JSON
    }
    throw new ApiError(message, response.status)
  }
  if (options.raw) return (await response.text()) as T
  if (response.status === 204) return undefined as T
  return (await response.json()) as T
}

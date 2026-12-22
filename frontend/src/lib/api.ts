// Typed client for the Provena API. Shapes mirror app/schemas/*.py.

export type SourceType = 'pdf' | 'docx' | 'csv' | 'web' | 'image'
export type SourceStatus = 'processing' | 'ready' | 'failed'

export interface Source {
  id: string
  doc_name: string
  source_type: SourceType
  status: SourceStatus
  chunk_count: number
  error: string | null
  notice: string | null
  url: string | null
  created_at: string
  updated_at: string
}

export interface Citation {
  doc_name: string
  page: number | null
  line_start: number | null
  line_end: number | null
  url: string | null
  snippet: string | null
  label: string
}

export interface ChatResponse {
  answer: string
  citations: Citation[]
  found: boolean
  intent: 'question' | 'buying' | 'smalltalk'
}

export interface Lead {
  id: string
  name: string
  email: string
  phone: string | null
  interest: string | null
  score: number
  created_at: string
  updated_at: string
}

export interface Health {
  status: string
  app: string
  mongo: 'up' | 'down'
}

// ---------- admin key ----------

const KEY_STORAGE = 'provena.adminKey'

export const adminKey = {
  get: () => localStorage.getItem(KEY_STORAGE),
  set: (key: string) => localStorage.setItem(KEY_STORAGE, key),
  clear: () => localStorage.removeItem(KEY_STORAGE),
}

/** Fired when an admin call returns 401, so the app can return to sign-in. */
export const UNAUTHORIZED_EVENT = 'provena:unauthorized'

// ---------- errors ----------

export class ApiError extends Error {
  status: number
  code: string

  constructor(status: number, code: string, message: string) {
    super(message)
    this.status = status
    this.code = code
  }
}

interface RequestOptions extends RequestInit {
  /** Send the admin key (default true). */
  admin?: boolean
  /** Use this key instead of the stored one (sign-in check). */
  key?: string
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { admin = true, key, ...init } = options
  const headers = new Headers(init.headers)
  const adminValue = key ?? (admin ? adminKey.get() : null)
  if (adminValue) headers.set('X-Admin-Key', adminValue)
  if (init.body && !(init.body instanceof FormData)) {
    headers.set('Content-Type', 'application/json')
  }

  let res: Response
  try {
    res = await fetch(path, { ...init, headers })
  } catch {
    throw new ApiError(0, 'network_error', 'Cannot reach the Provena API. Is the server running?')
  }
  if (res.status === 204) return undefined as T

  const body = await res.json().catch(() => null)
  if (!res.ok) {
    // Provena errors: {error, message}. FastAPI validation errors: {detail: [...]}.
    const message =
      body?.message ??
      (Array.isArray(body?.detail) ? body.detail[0]?.msg?.replace(/^Value error, /, '') : body?.detail) ??
      `Request failed (${res.status})`
    if (res.status === 401 && admin && !key) window.dispatchEvent(new Event(UNAUTHORIZED_EVENT))
    throw new ApiError(res.status, body?.error ?? 'request_failed', message)
  }
  return body as T
}

// ---------- endpoints ----------

export const api = {
  health: () => request<Health>('/health', { admin: false }),
  checkKey: (key: string) => request<{ status: string }>('/api/v1/admin/ping', { key }),

  listSources: () => request<Source[]>('/api/v1/sources'),
  uploadSource: (file: File) => {
    const form = new FormData()
    form.append('file', file)
    return request<Source>('/api/v1/sources/upload', { method: 'POST', body: form })
  },
  addUrl: (url: string) =>
    request<Source>('/api/v1/sources/url', { method: 'POST', body: JSON.stringify({ url }) }),
  deleteSource: (id: string) =>
    request<void>(`/api/v1/sources/${encodeURIComponent(id)}`, { method: 'DELETE' }),

  /** sourceIds: only search these sources; omit for all. */
  chat: (message: string, sourceIds?: string[]) =>
    request<ChatResponse>('/api/v1/chat', {
      method: 'POST',
      // Sends the admin key so the owner's own testing isn't rate-limited.
      body: JSON.stringify(sourceIds ? { message, source_ids: sourceIds } : { message }),
    }),

  listLeads: (minScore = 0) => request<Lead[]>(`/api/v1/leads?min_score=${minScore}`),
}

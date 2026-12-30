// Typed client for the Provena API. Shapes mirror app/schemas/*.py.

export type SourceType = 'pdf' | 'docx' | 'csv' | 'web' | 'image' | 'xlsx' | 'pptx' | 'txt'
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

/** The pages found on a website; nothing is added yet. */
export interface SitePages {
  host: string
  pages: string[]
  /** Can be more than are listed. */
  total: number
}

export interface Citation {
  doc_name: string
  page: number | null
  line_start: number | null
  line_end: number | null
  url: string | null
  snippet: string | null
  /** Its passage id, to look up the topics in it. */
  passage: string | null
  label: string
}

export interface ChatResponse {
  answer: string
  citations: Citation[]
  found: boolean
  /** general: not from documents, because there are none yet. */
  intent: 'question' | 'buying' | 'smalltalk' | 'general'
  /** The chat it was saved in; null if saving failed. */
  chat_id: string | null
  /** How long it took; null: from before this was measured. */
  ms: number | null
  /** Only for the main account. Cost in US dollars, at the paid plan's prices. */
  usage: { ai_ms: number; input_tokens: number; output_tokens: number; cost: number } | null
}

export interface ChatSummary {
  id: string
  title: string
  updated_at: string
}

export interface SavedChat extends ChatSummary {
  turns: { question: string; reply: ChatResponse }[]
}

export interface ChatTurn {
  question: string
  answer: string
}

/** How the signed-in person's assistant talks. */
export interface AssistantSettings {
  business_name: string
  tone: 'friendly' | 'formal' | 'brief'
  /** Opens a new chat. Empty: the built-in one. */
  greeting: string
  /** Said when the documents have no answer. Empty: the built-in text. */
  fallback: string
  starter_questions: string[]
  instructions: string
}

/** A question the documents could not answer. */
export interface MissingQuestion {
  id: string
  question: string
  /** The question before it, for a follow-up that makes no sense alone. */
  about: string | null
  times: number
  last_asked: string
}

export interface QuickAnswer {
  id: string
  question: string
  answer: string
  updated_at: string
}

export interface Answers {
  missing: MissingQuestion[]
  quick: QuickAnswer[]
}

export interface QuickAnswerInput {
  /** The answer to change; absent for a new one. */
  id?: string
  question: string
  answer: string
  /** The missing question it answers, which then leaves the list. */
  missing_id?: string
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

export interface LeadInput {
  name: string
  email: string
  phone: string
  interest: string
  /** The question that led to it; asking about prices raises the score. */
  message: string
}

/** This month's chats of everyone together. */
export interface UsageReport {
  questions: number
  average_ms: number
  /** US dollars, estimated at the paid plan's prices. */
  cost: number
  /** Most questions first. `owner` null: the main account. */
  people: { owner: string | null; questions: number; average_ms: number; cost: number }[]
  requests_today: number
  /** 0: no limit. */
  requests_per_day: number
}

export interface Health {
  status: string
  app: string
  mongo: 'up' | 'down'
}

/** Who is signed in with Google. */
export interface SessionUser {
  email: string
  name: string
}

export interface SessionInfo {
  /** false: the Graph screen is not set up on this server, so it is hidden. */
  graph: boolean
  /** null: Google sign-in is not set up on this server. */
  google_client_id: string | null
  user: SessionUser | null
}

export interface SourceGraph {
  source_id: string
  doc_name: string
  status: 'none' | 'waiting' | 'building' | 'ready' | 'failed'
  /** AI requests a full build needs, and how many are done. */
  requests: number
  done: number
  error: string | null
  built_at: string | null
}

export interface GraphOverview {
  configured: boolean
  /** AI requests a day that build graphs of new documents by themselves; 0: off. */
  auto_limit: number
  auto_left: number
  sources: SourceGraph[]
}

export interface Graph {
  /** Best connected first. */
  nodes: { key: string; name: string; type: string; mentions: number; named: boolean }[]
  edges: { source: string; target: string; labels: string[] }[]
  total_nodes: number
}

export interface Passage {
  id: string
  label: string
  text: string
  /** Parts of `text` that state the chosen link. */
  quotes: string[]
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
  details: Record<string, unknown>

  constructor(status: number, code: string, message: string, details: Record<string, unknown> = {}) {
    super(message)
    this.status = status
    this.code = code
    this.details = details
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
    throw new ApiError(0, 'network_error', 'Cannot reach Provena right now. Check your connection and try again.')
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
    throw new ApiError(res.status, body?.error ?? 'request_failed', message, body?.details)
  }
  return body as T
}

/** "?a=1&b=2" from the values that are set. */
function query(values: Record<string, string | null>) {
  const set = Object.entries(values).filter((e): e is [string, string] => e[1] !== null)
  return set.length ? `?${new URLSearchParams(set)}` : ''
}

// ---------- endpoints ----------

export const api = {
  health: () => request<Health>('/health', { admin: false }),
  checkKey: (key: string) => request<{ status: string }>('/api/v1/admin/ping', { key }),

  session: () => request<SessionInfo>('/api/v1/auth/session', { admin: false }),
  googleSignIn: (credential: string) =>
    request<SessionUser>('/api/v1/auth/google', {
      method: 'POST',
      admin: false,
      body: JSON.stringify({ credential }),
    }),
  signOut: () => request<void>('/api/v1/auth/logout', { method: 'POST', admin: false }),

  listSources: () => request<Source[]>('/api/v1/sources'),
  uploadSource: (file: File) => {
    const form = new FormData()
    form.append('file', file)
    return request<Source>('/api/v1/sources/upload', { method: 'POST', body: form })
  },
  addUrl: (url: string) =>
    request<Source>('/api/v1/sources/url', { method: 'POST', body: JSON.stringify({ url }) }),
  findPages: (url: string) =>
    request<SitePages>('/api/v1/sources/site', { method: 'POST', body: JSON.stringify({ url }) }),
  addUrls: (urls: string[]) =>
    request<Source[]>('/api/v1/sources/urls', { method: 'POST', body: JSON.stringify({ urls }) }),
  deleteSource: (id: string) =>
    request<void>(`/api/v1/sources/${encodeURIComponent(id)}`, { method: 'DELETE' }),

  /** history: earlier turns, oldest first. chatId: null starts a new chat. sourceIds: omit for all. */
  chat: (message: string, history: ChatTurn[], chatId: string | null, sourceIds?: string[]) =>
    request<ChatResponse>('/api/v1/chat', {
      method: 'POST',
      // Sends the admin key so the owner's own testing isn't rate-limited.
      body: JSON.stringify({ message, history, chat_id: chatId, source_ids: sourceIds }),
    }),
  listChats: () => request<ChatSummary[]>('/api/v1/chats'),
  readChat: (id: string) => request<SavedChat>(`/api/v1/chats/${encodeURIComponent(id)}`),
  deleteChat: (id: string) => request<void>(`/api/v1/chats/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  starters: () => request<{ questions: string[] }>('/api/v1/chat/starters'),

  answers: () => request<Answers>('/api/v1/answers'),
  saveAnswer: ({ id, ...body }: QuickAnswerInput) =>
    request<QuickAnswer>(id ? `/api/v1/answers/${encodeURIComponent(id)}` : '/api/v1/answers', {
      method: id ? 'PUT' : 'POST',
      body: JSON.stringify(body),
    }),
  deleteAnswer: (id: string) => request<void>(`/api/v1/answers/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  dismissQuestion: (id: string) =>
    request<void>(`/api/v1/answers/missing/${encodeURIComponent(id)}`, { method: 'DELETE' }),

  assistant: () => request<AssistantSettings>('/api/v1/settings'),
  saveAssistant: (settings: AssistantSettings) =>
    request<AssistantSettings>('/api/v1/settings', { method: 'PUT', body: JSON.stringify(settings) }),

  graphSources: () => request<GraphOverview>('/api/v1/graph/sources'),
  buildGraph: (id: string) =>
    request<GraphOverview>(`/api/v1/graph/sources/${encodeURIComponent(id)}/build`, { method: 'POST' }),
  graph: (sourceId: string | null) => request<Graph>(`/api/v1/graph${query({ source_id: sourceId })}`),
  answerGraph: (passages: string[], answer: string) =>
    request<Graph>('/api/v1/graph/answer', { method: 'POST', body: JSON.stringify({ passages, answer }) }),
  passages: (topic: string, other: string | null, sourceId: string | null) =>
    request<Passage[]>(`/api/v1/graph/passages${query({ topic, other, source_id: sourceId })}`),

  /** null: only the main account may see it. */
  usage: () => request<UsageReport | null>('/api/v1/usage'),

  sendLead: (lead: LeadInput) =>
    request<{ status: string }>('/api/v1/leads', { method: 'POST', body: JSON.stringify(lead) }),
  listLeads: (minScore = 0) => request<Lead[]>(`/api/v1/leads?min_score=${minScore}`),
}

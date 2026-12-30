/**
 * Provena visitor chat widget.
 *
 * Embed on any page:
 *   <script src="https://YOUR-SERVER/widget.js" data-title="Ask us" defer></script>
 *
 * Optional attributes: data-title, data-color (hex), data-api (API origin;
 * defaults to where this script was loaded from).
 *
 * No framework: plain DOM inside a Shadow DOM, so the host page's CSS cannot
 * leak in and ours cannot leak out. All text goes in via textContent, never
 * innerHTML, so answers and sources can't inject markup.
 */

import css from './widget.css?inline'

interface Citation {
  label: string
  snippet: string | null
  url: string | null
}
interface ChatReply {
  answer: string
  citations: Citation[]
  found: boolean
  intent: 'question' | 'buying' | 'smalltalk'
}

const script = document.currentScript as HTMLScriptElement | null
const API = (script?.dataset.api || (script ? new URL(script.src).origin : location.origin)).replace(/\/$/, '')
const TITLE = script?.dataset.title || 'Ask us'
const COLOR = /^#[0-9a-f]{3,8}$/i.test(script?.dataset.color ?? '') ? script!.dataset.color! : '#171717'
const LEAD_DONE_KEY = 'provena.leadSent'

// Browsers can refuse storage (private mode, sandboxed frames) by throwing.
const leadSent = {
  get: () => {
    try {
      return sessionStorage.getItem(LEAD_DONE_KEY) !== null
    } catch {
      return false
    }
  },
  set: () => {
    try {
      sessionStorage.setItem(LEAD_DONE_KEY, '1')
    } catch {
      /* the form may be offered again; nothing else depends on it */
    }
  },
}

// ---------- tiny DOM helper ----------

type Attrs = Record<string, string | boolean | ((e: Event) => void)>

function h<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  attrs: Attrs = {},
  ...children: (Node | string | null | false)[]
): HTMLElementTagNameMap[K] {
  const el = document.createElement(tag)
  for (const [k, v] of Object.entries(attrs)) {
    if (typeof v === 'function') el.addEventListener(k.slice(2), v)
    else if (v === true) el.setAttribute(k, '')
    else if (v !== false) el.setAttribute(k, v)
  }
  for (const c of children) if (c) el.append(c)
  return el
}

function svg(path: string): SVGSVGElement {
  const s = document.createElementNS('http://www.w3.org/2000/svg', 'svg')
  s.setAttribute('viewBox', '0 0 24 24')
  s.setAttribute('aria-hidden', 'true')
  s.innerHTML = path // static icon markup only
  return s
}
const ICON_CHAT = '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>'
const ICON_CLOSE = '<path d="M18 6 6 18M6 6l12 12"/>'
const ICON_SEND = '<path d="m22 2-7 20-4-9-9-4Z"/><path d="M22 2 11 13"/>'

// ---------- answer formatting ----------

/** **bold** spans as <strong>, everything else as plain text nodes. */
function inline(text: string): Node[] {
  return text.split(/(\*\*[^*]+\*\*)/g).filter(Boolean).map((part) =>
    /^\*\*[^*]+\*\*$/.test(part) ? h('strong', {}, part.slice(2, -2)) : document.createTextNode(part),
  )
}

/**
 * The answer's small Markdown subset: paragraphs, "- " / "1. " lists, bold.
 * Built from text nodes only, so nothing in an answer can become markup.
 */
function formatAnswer(md: string): HTMLElement {
  const box = h('div', { class: 'answer' })
  let list: HTMLElement | null = null
  let para: string[] = []
  const flushPara = () => {
    if (para.length) box.append(h('p', {}, ...inline(para.join(' '))))
    para = []
  }
  for (const raw of md.split(/\r?\n/)) {
    const line = raw.trim()
    const bullet = /^[-*•]\s+(.*)$/.exec(line)
    const numbered = /^(\d+)[.)]\s+(.*)$/.exec(line)
    if (bullet || numbered) {
      flushPara()
      const tag = bullet ? 'ul' : 'ol'
      if (!list || list.tagName.toLowerCase() !== tag) {
        // Keep the answer's own number: a list resumes after a gap or sub-list.
        list = h(tag, numbered ? { start: numbered[1] } : {})
        box.append(list)
      }
      list.append(h('li', {}, ...inline(bullet ? bullet[1] : numbered![2])))
    } else if (!line) {
      flushPara()
      list = null
    } else {
      list = null
      para.push(line.replace(/^#+\s*/, ''))
    }
  }
  flushPara()
  return box
}

// ---------- API ----------

async function post<T>(path: string, body: unknown): Promise<T> {
  let res: Response
  try {
    res = await fetch(`${API}${path}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    })
  } catch {
    throw new Error('Cannot reach the assistant right now. Please try again.')
  }
  const data = await res.json().catch(() => null)
  if (!res.ok) {
    const detail = Array.isArray(data?.detail) ? data.detail[0] : null
    const field = detail?.loc?.[detail.loc.length - 1]
    throw new Error(
      data?.message ?? (detail ? `${field ? `${field}: ` : ''}${detail.msg.replace(/^Value error, /, '')}` : 'Something went wrong. Please try again.'),
    )
  }
  return data as T
}

// ---------- UI ----------

function mount() {
  const host = h('div', { id: 'provena-widget' })
  const root = host.attachShadow({ mode: 'open' })
  root.append(h('style', {}, css))
  host.style.setProperty('--pv-accent', COLOR)

  const log = h('div', { class: 'log', role: 'log', 'aria-live': 'polite' })
  const input = h('textarea', {
    rows: '1',
    maxlength: '2000',
    placeholder: 'Type your question…',
    'aria-label': 'Your question',
  })
  const send = h('button', { type: 'submit', class: 'send', 'aria-label': 'Send' }, svg(ICON_SEND))
  const form = h('form', { class: 'composer' }, input, send)

  const panel = h(
    'section',
    { class: 'panel', role: 'dialog', 'aria-label': TITLE, hidden: true },
    h(
      'header',
      {},
      h('div', {}, h('strong', {}, TITLE), h('span', {}, 'Answers from our own documents')),
      h('button', { class: 'icon', 'aria-label': 'Close chat', onclick: () => toggle(false) }, svg(ICON_CLOSE)),
    ),
    log,
    form,
    h('footer', {}, 'Powered by Provena'),
  )
  const launcher = h(
    'button',
    { class: 'launcher', 'aria-label': `Open chat: ${TITLE}`, 'aria-expanded': 'false', onclick: () => toggle() },
    svg(ICON_CHAT),
  )
  root.append(panel, launcher)
  document.body.append(host)

  let lastQuestion = ''
  // The last questions and answers, so "how much is it?" is understood.
  const history: { question: string; answer: string }[] = []
  let starters: HTMLElement | null = null
  let busy = false
  let leadForm: HTMLElement | null = null
  let leadOfferOpen = true // false once the visitor sent the form or said "Not now"

  function toggle(open = panel.hidden) {
    panel.hidden = !open
    launcher.setAttribute('aria-expanded', String(open))
    launcher.replaceChildren(svg(open ? ICON_CLOSE : ICON_CHAT))
    if (open) {
      if (!log.childElementCount) {
        bubble('bot', `Hi! Ask me anything about us. I answer from our own documents and show where each answer comes from.`)
        showStarters()
      }
      input.focus()
    }
  }

  /** Example questions as buttons, until the visitor asks something. */
  async function showStarters() {
    const box = h('div', { class: 'starters' })
    starters = box
    log.append(box)
    const reply = await fetch(`${API}/api/v1/chat/starters`)
      .then((r) => (r.ok ? r.json() : null))
      .catch(() => null) // only a help: the chat works without them
    for (const q of (reply?.questions ?? []) as string[]) {
      box.append(h('button', { type: 'button', class: 'starter', onclick: () => { input.focus(); ask(q) } }, q))
    }
  }

  function bubble(who: 'bot' | 'user' | 'error', text: string): HTMLElement {
    const el = h('div', { class: `msg ${who}` }, h('p', {}, text))
    log.append(el)
    log.scrollTop = log.scrollHeight
    return el
  }

  /** Show the newest message, but never push its start out of view. */
  function reveal(first: HTMLElement) {
    const top = first.getBoundingClientRect().top - log.getBoundingClientRect().top + log.scrollTop
    log.scrollTop = Math.min(log.scrollHeight - log.clientHeight, top - 8)
  }

  function citations(list: Citation[]): HTMLElement {
    const quote = h('blockquote', { hidden: true })
    let openIdx = -1
    const chips = list.map((c, i) => {
      const chip = h('button', { type: 'button', class: 'chip', title: c.label, 'aria-expanded': 'false' }, c.label)
      chip.addEventListener('click', () => {
        openIdx = openIdx === i ? -1 : i
        chips.forEach((x, j) => x.setAttribute('aria-expanded', String(j === openIdx)))
        quote.hidden = openIdx < 0
        if (openIdx >= 0) {
          quote.replaceChildren(c.snippet ?? 'No preview available.')
          if (c.url) quote.append(h('a', { href: c.url, target: '_blank', rel: 'noopener noreferrer' }, 'Open page'))
          quote.scrollIntoView({ block: 'nearest' })
        }
      })
      return chip
    })
    return h('div', { class: 'sources' }, h('div', { class: 'chips' }, ...chips), quote)
  }

  function showLeadForm(reason: string) {
    if (leadForm || !leadOfferOpen || leadSent.get()) return
    const error = h('p', { class: 'err', hidden: true })
    const submit = h('button', { type: 'submit', class: 'primary' }, 'Send my details')
    const field = (name: string, label: string, type = 'text', required = false) =>
      h(
        'label',
        {},
        h('span', {}, label + (required ? '' : ' (optional)')),
        h('input', { name, type, required, autocomplete: name === 'interest' ? 'off' : name }),
      )
    const f = h(
      'form',
      { class: 'lead' },
      h('p', { class: 'lead-title' }, reason),
      field('name', 'Name', 'text', true),
      field('email', 'Email', 'email', true),
      field('tel', 'Phone', 'tel'),
      field('interest', 'What are you interested in?'),
      error,
      h(
        'div',
        { class: 'row' },
        submit,
        h('button', { type: 'button', class: 'ghost', onclick: () => dismiss() }, 'Not now'),
      ),
    )
    const close = () => {
      f.remove()
      leadForm = null
    }
    const dismiss = () => {
      leadOfferOpen = false // asked once is enough
      close()
      input.focus()
    }
    f.addEventListener('submit', async (e) => {
      e.preventDefault()
      const data = new FormData(f)
      const value = (k: string) => String(data.get(k) ?? '').trim()
      submit.disabled = true
      error.hidden = true
      try {
        await post('/api/v1/leads', {
          name: value('name'),
          email: value('email'),
          phone: value('tel'),
          interest: value('interest'),
          message: lastQuestion,
        })
        leadOfferOpen = false
        leadSent.set()
        close()
        bubble('bot', `Thanks, ${value('name').split(' ')[0]}! Our team will get back to you soon.`)
      } catch (err) {
        error.textContent = (err as Error).message
        error.hidden = false
        submit.disabled = false
      }
    })
    leadForm = f
    log.append(f) // focus stays put: the visitor may be typing the next question
  }

  async function ask(question: string) {
    if (!question || busy) return
    busy = true
    send.disabled = true
    lastQuestion = question
    starters?.remove()
    input.value = ''
    const asked = bubble('user', question)
    const typing = h('div', { class: 'msg bot typing', 'aria-label': 'Assistant is typing' }, h('span'), h('span'), h('span'))
    log.append(typing)
    log.scrollTop = log.scrollHeight
    try {
      const reply = await post<ChatReply>('/api/v1/chat', { message: question, history })
      typing.remove()
      const el = h('div', { class: 'msg bot' }, formatAnswer(reply.answer))
      log.append(el)
      if (reply.intent === 'smalltalk') {
        log.scrollTop = log.scrollHeight
        return
      }
      history.push({ question, answer: reply.answer.slice(0, 1000) })
      if (history.length > 3) history.shift()
      if (!reply.found) el.classList.add('muted')
      if (reply.citations.length) el.append(citations(reply.citations))
      if (reply.intent === 'buying') showLeadForm('Want a quote or a call back? Leave your details.')
      else if (!reply.found) showLeadForm('We can answer this personally. Leave your details.')
      reveal(asked)
    } catch (err) {
      typing.remove()
      bubble('error', (err as Error).message)
    } finally {
      busy = false
      send.disabled = false
    }
  }

  form.addEventListener('submit', (e) => {
    e.preventDefault()
    ask(input.value.trim())
  })
  input.addEventListener('keydown', (e) => {
    // isComposing: Enter is choosing a word in a Japanese, Chinese... keyboard.
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
      e.preventDefault()
      ask(input.value.trim())
    }
  })
  root.addEventListener('keydown', (e) => {
    if ((e as KeyboardEvent).key === 'Escape' && !panel.hidden) {
      toggle(false)
      launcher.focus()
    }
  })
}

if (!document.getElementById('provena-widget')) {
  if (document.body) mount()
  else document.addEventListener('DOMContentLoaded', mount)
}

import { Bot, ChevronDown, FileText, Globe, Loader2, MessageCircle, RotateCcw, SendHorizontal, X } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { toast } from 'sonner'

import { Answer } from '@/components/Answer'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { useSendLead, useSources, useStarters } from '@/hooks/queries'
import { api, type ChatResponse, type ChatTurn, type Citation, type Source } from '@/lib/api'
import { cn } from '@/lib/utils'

type Message =
  | { role: 'user'; text: string; scope: string }
  | { role: 'bot'; reply: ChatResponse }
  | { role: 'note'; text: string }
  | { role: 'error'; text: string }

/** The last answered questions, so a follow-up ("how much is it?") is understood. */
function recentTurns(messages: Message[]): ChatTurn[] {
  const turns: ChatTurn[] = []
  messages.forEach((m, i) => {
    const asked = messages[i - 1]
    if (m.role === 'bot' && m.reply.intent !== 'smalltalk' && asked?.role === 'user')
      turns.push({ question: asked.text, answer: m.reply.answer.slice(0, 1000) })
  })
  return turns.slice(-3)
}

/**
 * Floating chat on every console screen. The owner picks which sources to ask
 * about (multi-select). A question about prices, or one the sources cannot answer,
 * brings up the contact form: this is where leads come from.
 */
export function ChatBubble() {
  const [open, setOpen] = useState(false)
  const [messages, setMessages] = useState<Message[]>([])
  const [draft, setDraft] = useState('')
  const [busy, setBusy] = useState(false)
  // Sent or "Not now": asked once per conversation is enough.
  const [leadDone, setLeadDone] = useState(false)
  // null = every ready source, including ones added later.
  const [selected, setSelected] = useState<string[] | null>(null)
  const end = useRef<HTMLDivElement>(null)
  const lastAsked = useRef<HTMLDivElement>(null)
  const input = useRef<HTMLTextAreaElement>(null)

  const ready = (useSources().data ?? []).filter((s) => s.status === 'ready')
  // Drop selections whose source was deleted.
  const picked = selected?.filter((id) => ready.some((s) => s.id === id)) ?? null
  const chosen = picked ?? ready.map((s) => s.id)
  const noSources = ready.length === 0
  const noneSelected = !noSources && chosen.length === 0
  const last = messages.at(-1)
  const offerLead =
    !leadDone && !busy && last?.role === 'bot' && last.reply.intent !== 'smalltalk' &&
    (last.reply.intent === 'buying' || !last.reply.found)
  const lastQuestion = messages.findLast((m) => m.role === 'user')?.text ?? ''
  const starters = useStarters().data?.questions ?? []

  useEffect(() => {
    // The contact form is tall: start at the question, so the answer stays in view.
    if (offerLead) lastAsked.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    else end.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
  }, [messages, busy, open, offerLead])

  useEffect(() => {
    if (!open) return
    input.current?.focus()
    // Radix marks Escape as handled when it closes the source dropdown;
    // only close the chat on an Escape nothing else used.
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && !e.defaultPrevented && setOpen(false)
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open])

  function scopeLabel() {
    if (picked === null || picked.length === ready.length) return 'All sources'
    if (picked.length === 1) return ready.find((s) => s.id === picked[0])?.doc_name ?? '1 source'
    return `${picked.length} of ${ready.length} sources`
  }

  async function ask(text: string) {
    const question = text.trim()
    if (!question || busy || noSources || noneSelected) return
    setDraft('')
    setMessages((m) => [...m, { role: 'user', text: question, scope: scopeLabel() }])
    setBusy(true)
    try {
      const all = picked === null || picked.length === ready.length
      const reply = await api.chat(question, recentTurns(messages), all ? undefined : picked)
      setMessages((m) => [...m, { role: 'bot', reply }])
    } catch (err) {
      const text = err instanceof Error ? err.message : 'Something went wrong.'
      toast.error(text) // UI-5: API errors as a toast, with the server's message
      setMessages((m) => [...m, { role: 'error', text }])
    } finally {
      setBusy(false)
    }
  }

  function toggle(id: string, on: boolean) {
    const next = on ? [...chosen, id] : chosen.filter((x) => x !== id)
    setSelected(next.length === ready.length ? null : next)
  }

  function submit(e: FormEvent) {
    e.preventDefault()
    ask(draft)
  }

  return (
    <>
      {open && (
        <section
          role="dialog"
          aria-label="Chat with your assistant"
          className="fixed right-4 bottom-24 z-50 flex h-[min(640px,calc(100svh-8rem))] w-[min(420px,calc(100vw-2rem))] flex-col overflow-hidden rounded-2xl border bg-white shadow-2xl md:right-6"
        >
          <header className="flex items-center gap-2 bg-neutral-900 px-4 py-3 text-white">
            <span className="flex size-8 items-center justify-center rounded-full bg-white/15">
              <Bot className="size-4" />
            </span>
            <div className="min-w-0 flex-1">
              <p className="text-sm font-semibold">Chat with your assistant</p>
              <p className="text-xs text-white/60">Answers only from the sources you pick</p>
            </div>
            {messages.length > 0 && !busy && (
              <button
                onClick={() => {
                  setMessages([])
                  setLeadDone(false)
                }}
                aria-label="Clear chat"
                className="rounded-md p-1.5 text-white/70 hover:bg-white/10 hover:text-white"
              >
                <RotateCcw className="size-4" />
              </button>
            )}
            <button
              onClick={() => setOpen(false)}
              aria-label="Close chat"
              className="rounded-md p-1.5 text-white/70 hover:bg-white/10 hover:text-white"
            >
              <X className="size-4" />
            </button>
          </header>

          <div className="flex items-center gap-2 border-b bg-neutral-50 px-3 py-2">
            <span className="text-xs text-muted-foreground">Ask about</span>
            <SourcePicker
              ready={ready}
              chosen={chosen}
              label={noSources ? 'No ready sources' : noneSelected ? 'Nothing selected' : scopeLabel()}
              onToggle={toggle}
              onAll={(on) => setSelected(on ? null : [])}
            />
          </div>

          <div className="flex-1 space-y-4 overflow-y-auto bg-neutral-50/50 p-4">
            {noSources ? (
              <EmptyHint>
                No ready sources yet.{' '}
                <a href="#/knowledge" onClick={() => setOpen(false)} className="font-medium text-foreground underline">
                  Add a document
                </a>{' '}
                to start chatting.
              </EmptyHint>
            ) : messages.length === 0 ? (
              <>
                <EmptyHint>
                  Pick the sources above, then ask anything they cover. Click a citation to see the exact text.
                </EmptyHint>
                <div className="flex flex-col items-start gap-2">
                  {starters.map((q) => (
                    <button
                      key={q}
                      onClick={() => ask(q)}
                      disabled={noneSelected}
                      className="rounded-2xl border bg-white px-3 py-1.5 text-left text-sm hover:border-neutral-400 disabled:opacity-60"
                    >
                      {q}
                    </button>
                  ))}
                </div>
              </>
            ) : null}
            {messages.map((m, i) => (
              <div key={i} ref={m.role === 'user' ? lastAsked : undefined}>
                <MessageView message={m} />
              </div>
            ))}
            {offerLead && last?.role === 'bot' && (
              <LeadForm
                title={
                  last.reply.intent === 'buying'
                    ? 'Want a quote or a call back? Leave your details.'
                    : 'We can answer this personally. Leave your details.'
                }
                question={lastQuestion}
                onSent={(name) => {
                  setLeadDone(true)
                  setMessages((m) => [
                    ...m,
                    { role: 'note', text: `Thanks, ${name.split(' ')[0]}! Your details are saved in Leads.` },
                  ])
                }}
                onDismiss={() => setLeadDone(true)}
              />
            )}
            {busy && (
              <div className="flex items-center gap-2 text-sm text-muted-foreground">
                <Loader2 className="size-4 animate-spin" /> Searching your sources…
              </div>
            )}
            <div ref={end} />
          </div>

          <form onSubmit={submit} className="border-t bg-white p-3">
            {noneSelected && (
              <p className="pb-2 text-xs text-amber-700">Select at least one source to ask a question.</p>
            )}
            <div className="flex items-end gap-2">
              <Textarea
                ref={input}
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={(e) => {
                  // isComposing: Enter is choosing a word in a Japanese, Chinese... keyboard.
                  if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                    e.preventDefault()
                    ask(draft)
                  }
                }}
                placeholder={noSources ? 'Add a source first' : 'Ask a question…'}
                disabled={noSources}
                rows={1}
                maxLength={2000}
                className="max-h-32 min-h-9 resize-none"
                aria-label="Question"
              />
              <Button
                type="submit"
                size="icon"
                disabled={busy || !draft.trim() || noSources || noneSelected}
                aria-label="Send"
              >
                <SendHorizontal />
              </Button>
            </div>
          </form>
        </section>
      )}

      <button
        onClick={() => setOpen((o) => !o)}
        aria-label={open ? 'Close chat' : 'Open chat'}
        aria-expanded={open}
        className="fixed right-4 bottom-4 z-50 flex size-14 items-center justify-center rounded-full bg-neutral-900 text-white shadow-lg transition-transform hover:scale-105 md:right-6 md:bottom-6"
      >
        {open ? <X className="size-6" /> : <MessageCircle className="size-6" />}
      </button>
    </>
  )
}

function SourcePicker({
  ready,
  chosen,
  label,
  onToggle,
  onAll,
}: {
  ready: Source[]
  chosen: string[]
  label: string
  onToggle: (id: string, on: boolean) => void
  onAll: (on: boolean) => void
}) {
  const allOn = ready.length > 0 && chosen.length === ready.length
  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        disabled={ready.length === 0}
        className="flex min-w-0 flex-1 items-center gap-1.5 rounded-md border bg-white px-2.5 py-1.5 text-left text-xs font-medium hover:bg-neutral-50 disabled:opacity-60"
      >
        <FileText className="size-3.5 shrink-0 text-muted-foreground" />
        <span className="truncate">{label}</span>
        <ChevronDown className="ml-auto size-3.5 shrink-0 text-muted-foreground" />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="w-72 max-w-[calc(100vw-2rem)]">
        <DropdownMenuLabel className="text-xs font-normal text-muted-foreground">
          {chosen.length} of {ready.length} selected
        </DropdownMenuLabel>
        <DropdownMenuCheckboxItem
          checked={allOn}
          onCheckedChange={(on) => onAll(on === true)}
          onSelect={(e) => e.preventDefault()}
          className="font-medium"
        >
          All sources
        </DropdownMenuCheckboxItem>
        <DropdownMenuSeparator />
        <div className="max-h-64 overflow-y-auto">
          {ready.map((s) => (
            <DropdownMenuCheckboxItem
              key={s.id}
              checked={chosen.includes(s.id)}
              onCheckedChange={(on) => onToggle(s.id, on === true)}
              onSelect={(e) => e.preventDefault()} // keep the menu open for multi-select
            >
              {s.source_type === 'web' ? (
                <Globe className="text-muted-foreground" />
              ) : (
                <FileText className="text-muted-foreground" />
              )}
              <span className="truncate" title={s.doc_name}>
                {s.doc_name}
              </span>
              <span className="ml-auto pl-2 text-[10px] text-muted-foreground uppercase">{s.source_type}</span>
            </DropdownMenuCheckboxItem>
          ))}
        </div>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

function LeadForm({
  title,
  question,
  onSent,
  onDismiss,
}: {
  title: string
  question: string
  onSent: (name: string) => void
  onDismiss: () => void
}) {
  const send = useSendLead()

  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const data = new FormData(e.currentTarget)
    const value = (key: string) => String(data.get(key) ?? '').trim()
    const name = value('name')
    send.mutate(
      { name, email: value('email'), phone: value('phone'), interest: value('interest'), message: question },
      { onSuccess: () => onSent(name) },
    )
  }

  return (
    <form onSubmit={submit} className="space-y-2 rounded-xl border bg-white p-3">
      <p className="text-sm font-medium">{title}</p>
      <Input name="name" placeholder="Name" aria-label="Name" required maxLength={100} />
      <Input name="email" type="email" placeholder="Email" aria-label="Email" required />
      <Input name="phone" type="tel" placeholder="Phone (optional)" aria-label="Phone (optional)" />
      <Input
        name="interest"
        placeholder="Interested in (optional)"
        aria-label="Interested in (optional)"
      />
      {send.error && <p className="text-xs text-destructive">{send.error.message}</p>}
      <div className="flex gap-2">
        <Button type="submit" size="sm" disabled={send.isPending}>
          {send.isPending && <Loader2 className="animate-spin" />} Send my details
        </Button>
        <Button type="button" size="sm" variant="ghost" onClick={onDismiss}>
          Not now
        </Button>
      </div>
    </form>
  )
}

function EmptyHint({ children }: { children: React.ReactNode }) {
  return <p className="px-4 pt-8 text-center text-sm text-muted-foreground">{children}</p>
}

function MessageView({ message: m }: { message: Message }) {
  if (m.role === 'user') {
    return (
      <div className="flex flex-col items-end gap-1">
        <p className="max-w-[85%] rounded-2xl rounded-br-sm bg-neutral-900 px-3.5 py-2 text-sm whitespace-pre-wrap text-white">
          {m.text}
        </p>
        <span className="text-[10px] text-muted-foreground">{m.scope}</span>
      </div>
    )
  }
  if (m.role === 'error') {
    return <p className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{m.text}</p>
  }
  if (m.role === 'note') {
    return (
      <p className="max-w-[92%] rounded-2xl rounded-bl-sm border bg-white px-3.5 py-2.5 text-sm">
        {m.text}{' '}
        <a href="#/leads" className="font-medium underline">
          See leads
        </a>
      </p>
    )
  }
  const { reply } = m
  const smalltalk = reply.intent === 'smalltalk'
  return (
    <div className="max-w-[92%] space-y-2">
      <div
        className={cn(
          'rounded-2xl rounded-bl-sm border px-3.5 py-2.5 text-sm',
          reply.found || smalltalk ? 'bg-white' : 'bg-neutral-50 text-muted-foreground',
        )}
      >
        <Answer text={reply.answer} />
      </div>
      {reply.citations.length > 0 && <Citations citations={reply.citations} />}
    </div>
  )
}

function Citations({ citations }: { citations: Citation[] }) {
  const [open, setOpen] = useState<number | null>(null)
  const active = open === null ? null : citations[open]

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap gap-1.5">
        {citations.map((c, i) => (
          <button
            key={i}
            onClick={() => setOpen(open === i ? null : i)}
            aria-expanded={open === i}
            className={cn(
              'inline-flex max-w-full items-center gap-1 rounded-md border px-2 py-0.5 text-xs transition-colors',
              open === i ? 'border-neutral-900 bg-neutral-900 text-white' : 'bg-white hover:bg-neutral-50',
            )}
          >
            <FileText className="size-3 shrink-0" />
            <span className="truncate">{c.label}</span>
          </button>
        ))}
      </div>
      {active && (
        <blockquote className="rounded-lg border-l-2 border-neutral-900 bg-white px-3 py-2 text-xs leading-relaxed whitespace-pre-wrap text-neutral-700">
          {active.snippet ?? 'No preview available.'}
          {active.url && (
            <a href={active.url} target="_blank" rel="noreferrer" className="mt-1 block underline">
              Open page
            </a>
          )}
        </blockquote>
      )}
    </div>
  )
}

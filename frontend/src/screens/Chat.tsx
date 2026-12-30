import { AlertCircle, ArrowUp, CheckCircle2, ChevronDown, FileText, Globe, Loader2, Network, Plus, Upload } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'

import { Answer } from '@/components/Answer'
import { AnswerGraph, passagesOf } from '@/components/AnswerGraph'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Input } from '@/components/ui/input'
import { keys, useAnswers, useAssistant, useSavedChat, useSendLead, useSources, useStarters } from '@/hooks/queries'
import { ACCEPT, MAX_MB, useUploadFiles } from '@/hooks/useUploadFiles'
import { api, type ChatResponse, type ChatTurn, type Citation, type SavedChat, type Source } from '@/lib/api'
import { groupSources } from '@/lib/sites'
import { cn } from '@/lib/utils'

type Message =
  | { role: 'user'; text: string; scope?: string }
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

interface ChatProps {
  /** Whether the graph is set up on this server. */
  graph: boolean
  /** Absent when signed in with the admin key. */
  name?: string
  /** A new chat was saved for the first time. */
  onSaved: (id: string) => void
}

/** A new chat, or a saved one opened again. The parent remounts it to switch chats. */
export function ChatScreen({ chatId, ...props }: ChatProps & { chatId: string | null }) {
  const [opened] = useState(chatId) // a new chat gets an id later; that needs no loading
  const saved = useSavedChat(opened)
  if (opened === null) return <Conversation {...props} />
  if (saved.data) return <Conversation saved={saved.data} {...props} />
  return (
    <div className="flex flex-1 items-center justify-center p-8 text-sm text-muted-foreground">
      {saved.isError ? saved.error.message : <Loader2 className="size-5 animate-spin" aria-label="Opening the chat" />}
    </div>
  )
}

function messagesOf(chat?: SavedChat): Message[] {
  return (chat?.turns ?? []).flatMap((t): Message[] => [
    { role: 'user', text: t.question },
    { role: 'bot', reply: t.reply },
  ])
}

/**
 * The owner picks which sources to ask about. A question about prices, or one the
 * sources cannot answer, brings up the contact form: this is where leads come from.
 */
function Conversation({ saved, graph, name, onSaved }: ChatProps & { saved?: SavedChat }) {
  const queryClient = useQueryClient()
  const [messages, setMessages] = useState<Message[]>(() => messagesOf(saved))
  const [old] = useState(messages.length) // already there when the chat was opened: these don't move
  const [draft, setDraft] = useState('')
  const [busy, setBusy] = useState(false)
  // Sent or "Not now": asked once per conversation is enough, and not again for an old one.
  const [leadDone, setLeadDone] = useState(Boolean(saved))
  // null = every ready source, including ones added later.
  const [selected, setSelected] = useState<string[] | null>(null)
  // Open by itself only where it fits beside the chat (the xl size).
  const [topicsOpen, setTopicsOpen] = useState(() => window.matchMedia('(min-width: 1280px)').matches)
  const [topicsOf, setTopicsOf] = useState<number | null>(null) // null: the latest answer
  const [added, setAdded] = useState<string[]>([]) // files uploaded from this chat
  const upload = useUploadFiles((source) => setAdded((ids) => [...ids, source.id]))
  const picker = useRef<HTMLInputElement>(null)
  const chatId = useRef(saved?.id ?? null)
  const here = useRef(true)
  const end = useRef<HTMLDivElement>(null)
  const lastAsked = useRef<HTMLDivElement>(null)

  const sources = useSources()
  const ready = (sources.data ?? []).filter((s) => s.status === 'ready')
  // Drop selections whose source was deleted.
  const picked = selected?.filter((id) => ready.some((s) => s.id === id)) ?? null
  const chosen = picked ?? ready.map((s) => s.id)
  // Nothing to search yet: the chat gives general answers and invites them to upload.
  const assistant = useAssistant()
  const quick = useAnswers().data?.quick ?? []
  const noSources = sources.isSuccess && ready.length === 0 && quick.length === 0
  const noneSelected = ready.length > 0 && chosen.length === 0
  const last = messages.at(-1)
  const offerLead =
    !leadDone && !busy && last?.role === 'bot' && last.reply.intent !== 'smalltalk' && last.reply.intent !== 'general' &&
    (last.reply.intent === 'buying' || !last.reply.found)
  const lastQuestion = messages.findLast((m) => m.role === 'user')?.text ?? ''
  const general = useStarters().data?.questions ?? []
  const starters = noSources ? [] : general.length ? general : ready.length ? openers(ready) : quick.slice(0, 3).map((a) => a.question)

  const hasTopics = (m?: Message) => graph && m?.role === 'bot' && passagesOf(m.reply).length > 0
  const topicsIndex = topicsOf ?? messages.findLastIndex(hasTopics)
  const shown = messages[topicsIndex]
  const asked = messages[topicsIndex - 1]

  useEffect(() => {
    here.current = true
    return () => {
      here.current = false
    }
  }, [])

  useEffect(() => {
    // The contact form is tall: start at the question, so the answer stays in view.
    const behavior = window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth'
    if (offerLead) lastAsked.current?.scrollIntoView({ behavior, block: 'start' })
    else end.current?.scrollIntoView({ behavior, block: 'nearest' })
  }, [messages, busy, offerLead])

  function scopeLabel() {
    if (picked === null || picked.length === ready.length) return 'All documents'
    if (picked.length === 1) return ready.find((s) => s.id === picked[0])?.doc_name ?? '1 document'
    const [first, ...others] = groupSources(ready).filter((g) => g.sources.some((s) => picked.includes(s.id)))
    if (first && others.length === 0 && first.sources.length === picked.length) return first.label
    return `${picked.length} of ${ready.length} documents`
  }

  async function ask(text: string) {
    const question = text.trim()
    if (!question || busy || noneSelected) return
    setDraft('')
    setMessages((m) => [...m, { role: 'user', text: question, scope: ready.length ? scopeLabel() : undefined }])
    setBusy(true)
    try {
      const all = picked === null || picked.length === ready.length
      const reply = await api.chat(question, recentTurns(messages), chatId.current, all ? undefined : picked)
      setTopicsOf(null)
      setMessages((m) => [...m, { role: 'bot', reply }])
      queryClient.invalidateQueries({ queryKey: keys.chats })
      queryClient.invalidateQueries({ queryKey: keys.answers }) // it may be a missing one
      if (reply.chat_id && reply.chat_id !== chatId.current) {
        chatId.current = reply.chat_id
        // They may have opened another screen while waiting: leave them there.
        if (here.current) onSaved(reply.chat_id)
      }
    } catch (err) {
      const text = err instanceof Error ? err.message : 'Something went wrong.'
      toast.error(text) // UI-5: API errors as a toast, with the server's message
      setMessages((m) => [...m, { role: 'error', text }])
    } finally {
      setBusy(false)
    }
  }

  function toggle(ids: string[], on: boolean) {
    const others = chosen.filter((id) => !ids.includes(id))
    const next = on ? [...others, ...ids] : others
    setSelected(next.length === ready.length ? null : next)
  }

  function showTopics(index: number) {
    const open = topicsOpen && index === topicsIndex
    setTopicsOpen(!open)
    setTopicsOf(index)
  }

  const chooseFiles = () => picker.current?.click()

  const composer = (
    <Composer
      draft={draft}
      onDraft={setDraft}
      onSend={() => ask(draft)}
      placeholder={noSources ? 'Ask me anything…' : 'Ask anything about your documents…'}
      canSend={!busy && !noneSelected}
      uploading={upload.isPending}
      onUpload={chooseFiles}
      warning={noneSelected ? 'Select at least one document to ask a question.' : undefined}
    >
      {ready.length > 0 && (
        <SourcePicker
          ready={ready}
          chosen={chosen}
          label={noneSelected ? 'Nothing selected' : scopeLabel()}
          onToggle={toggle}
          onAll={(on) => setSelected(on ? null : [])}
        />
      )}
    </Composer>
  )

  const uploads = (
    <>
      <input
        ref={picker}
        type="file"
        accept={ACCEPT}
        multiple
        hidden
        onChange={(e) => {
          upload.send(e.target.files)
          e.target.value = ''
        }}
      />
      <AddedFiles files={(sources.data ?? []).filter((s) => added.includes(s.id))} />
    </>
  )

  if (messages.length === 0) {
    return (
      <div className="flex flex-1 flex-col items-center justify-center gap-6 overflow-y-auto p-4 pb-[8vh]">
        {assistant.data?.greeting ? (
          <h1 className="max-w-3xl text-center text-2xl font-semibold tracking-tight break-words whitespace-pre-wrap">
            {assistant.data.greeting}
          </h1>
        ) : (
          // Kept hidden while the settings load, so the text does not change in front of them.
          <h1 className={cn('text-center text-2xl font-semibold tracking-tight', assistant.isPending && 'invisible')}>
            {greeting()}
            {name ? `, ${name.split(' ')[0]}` : ''}
          </h1>
        )}
        <div className="w-full max-w-3xl space-y-2">
          {composer}
          {uploads}
        </div>
        {sources.isError && !sources.data ? (
          <p className="text-center text-sm text-destructive">{sources.error.message}</p>
        ) : noSources ? (
          <UploadPrompt onUpload={chooseFiles} uploading={upload.isPending} />
        ) : (
          <div className="flex max-w-3xl flex-wrap justify-center gap-2">
            {starters.map((q) => (
              <button
                key={q}
                onClick={() => ask(q)}
                disabled={noneSelected}
                className="rounded-full border bg-white px-3 py-1.5 text-sm transition-colors hover:border-neutral-400 disabled:opacity-60"
              >
                {q}
              </button>
            ))}
          </div>
        )}
      </div>
    )
  }

  return (
    <div className="flex min-h-0 flex-1">
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="min-h-0 flex-1 overflow-y-auto">
          <div className="mx-auto max-w-3xl space-y-6 px-4 py-5">
            {messages.map((m, i) => (
              <div key={i} ref={m.role === 'user' ? lastAsked : undefined} className={cn('scroll-mt-4', i >= old && 'animate-in duration-200 fade-in slide-in-from-bottom-2')}>
                <MessageView
                  message={m}
                  topicsOpen={topicsOpen && i === topicsIndex}
                  onTopics={hasTopics(m) ? () => showTopics(i) : undefined}
                />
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
            {noSources && !busy && last?.role === 'bot' && last.reply.intent === 'general' && (
              <UploadPrompt onUpload={chooseFiles} uploading={upload.isPending} />
            )}
            {busy && (
              <div role="status" className="flex animate-in items-center gap-2 text-sm text-muted-foreground duration-200 fade-in">
                <span aria-hidden className="flex gap-1">
                  {[0, 150, 300].map((ms) => (
                    <span key={ms} className="dot size-1.5 rounded-full bg-neutral-500" style={{ animationDelay: `${ms}ms` }} />
                  ))}
                </span>
                {noSources ? 'Thinking' : 'Searching your documents'}
              </div>
            )}
            <div ref={end} />
          </div>
        </div>
        <div className="mx-auto w-full max-w-3xl space-y-2 px-4 pb-4">
          {uploads}
          {composer}
        </div>
      </div>
      {topicsOpen && shown?.role === 'bot' && (
        <AnswerGraph
          key={topicsIndex}
          reply={shown.reply}
          question={asked?.role === 'user' ? asked.text : ''}
          onClose={() => setTopicsOpen(false)}
        />
      )}
    </div>
  )
}

/** Opening questions about their own newest documents. They name the document, which search needs. */
function openers(ready: Source[]): string[] {
  const names = groupSources(ready)
    .slice(0, 3)
    .map((g) => (g.label.length > 60 ? `${g.label.slice(0, 59)}…` : g.label))
  if (names.length === 1) return [`What is ${names[0]} about?`, `What are the main topics in ${names[0]}?`]
  return names.map((name) => `What is ${name} about?`)
}

/** Shown while there are no documents: what the chat becomes with them. */
function UploadPrompt({ onUpload, uploading }: { onUpload: () => void; uploading: boolean }) {
  return (
    <div className="w-full max-w-3xl animate-in rounded-2xl border border-dashed border-neutral-300 bg-white p-4 duration-200 fade-in text-center">
      <p className="text-sm font-medium">Get answers from your own documents</p>
      <p className="mt-1 text-sm text-muted-foreground">
        You can ask me anything now. Upload a file, and I&apos;ll answer from it and show you the exact source.
      </p>
      <div className="mt-3 flex flex-wrap justify-center gap-2">
        <Button size="sm" onClick={onUpload} disabled={uploading}>
          {uploading ? <Loader2 className="animate-spin" /> : <Upload />} Upload a file
        </Button>
        <Button size="sm" variant="outline" asChild>
          <a href="#/knowledge">
            <Globe /> Add a website
          </a>
        </Button>
      </div>
      <p className="mt-2 text-xs text-muted-foreground">
        PDF, Word, Excel, PowerPoint, CSV, text or image · up to {MAX_MB} MB · only you can see them
      </p>
    </div>
  )
}

/** How far the files uploaded from this chat are. */
function AddedFiles({ files }: { files: Source[] }) {
  if (files.length === 0) return null
  return (
    <ul aria-live="polite" className="space-y-1 px-2 text-xs text-muted-foreground">
      {files.map((s) => (
        <li key={s.id} className="flex items-center gap-1.5">
          {s.status === 'ready' ? (
            <CheckCircle2 className="size-3.5 shrink-0 text-emerald-600" />
          ) : s.status === 'failed' ? (
            <AlertCircle className="size-3.5 shrink-0 text-red-600" />
          ) : (
            <Loader2 className="size-3.5 shrink-0 animate-spin" />
          )}
          <span className="min-w-0 truncate">
            {s.status === 'ready'
              ? `${s.doc_name} is ready. Ask me about it.`
              : s.status === 'failed'
                ? `${s.doc_name} could not be read: ${s.error ?? 'unknown problem'}`
                : `Reading ${s.doc_name}…`}
          </span>
        </li>
      ))}
    </ul>
  )
}

function greeting() {
  const hour = new Date().getHours()
  return hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening'
}

function Composer({
  draft,
  onDraft,
  onSend,
  placeholder,
  canSend,
  uploading,
  onUpload,
  warning,
  children,
}: {
  draft: string
  onDraft: (text: string) => void
  onSend: () => void
  placeholder: string
  canSend: boolean
  uploading: boolean
  onUpload: () => void
  warning?: string
  children: React.ReactNode
}) {
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault()
        onSend()
      }}
      className="rounded-3xl border bg-white p-2.5 shadow-sm transition-colors focus-within:border-neutral-400"
    >
      <textarea
        autoFocus
        value={draft}
        onChange={(e) => onDraft(e.target.value)}
        onKeyDown={(e) => {
          // isComposing: Enter is choosing a word in a Japanese, Chinese... keyboard.
          if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault()
            if (canSend) onSend()
          }
        }}
        placeholder={placeholder}
        rows={1}
        maxLength={2000}
        aria-label="Question"
        className="field-sizing-content max-h-40 min-h-9 w-full resize-none bg-transparent px-2 py-1 text-base md:text-sm outline-none placeholder:text-muted-foreground"
      />
      {warning && <p className="px-2 pb-1 text-xs text-amber-700">{warning}</p>}
      <div className="flex items-center gap-1">
        <DropdownMenu>
          <DropdownMenuTrigger
            aria-label="Add a document"
            title="Add a document"
            className="rounded-full p-2 text-neutral-600 hover:bg-neutral-100"
          >
            {uploading ? <Loader2 className="size-4 animate-spin" /> : <Plus className="size-4" />}
          </DropdownMenuTrigger>
          <DropdownMenuContent align="start" className="w-48">
            <DropdownMenuItem onSelect={onUpload}>
              <Upload /> Upload a file
            </DropdownMenuItem>
            <DropdownMenuItem asChild>
              <a href="#/knowledge">
                <Globe /> Add a website
              </a>
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
        {children}
        <Button type="submit" size="icon" disabled={!canSend || !draft.trim()} aria-label="Send" className="ml-auto rounded-full">
          <ArrowUp />
        </Button>
      </div>
    </form>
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
  onToggle: (ids: string[], on: boolean) => void
  onAll: (on: boolean) => void
}) {
  const allOn = ready.length > 0 && chosen.length === ready.length
  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        disabled={ready.length === 0}
        className="flex min-w-0 max-w-60 items-center gap-1.5 rounded-full px-2.5 py-1.5 text-left text-xs font-medium hover:bg-neutral-100 disabled:opacity-60"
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
          All documents
        </DropdownMenuCheckboxItem>
        <DropdownMenuSeparator />
        <div className="max-h-64 overflow-y-auto">
          {groupSources(ready).map(({ key, label, site, sources }) => (
            <DropdownMenuCheckboxItem
              key={key}
              checked={sources.every((s) => chosen.includes(s.id))}
              onCheckedChange={(on) => onToggle(sources.map((s) => s.id), on === true)}
              onSelect={(e) => e.preventDefault()} // keep the menu open for multi-select
            >
              {sources[0].source_type === 'web' ? (
                <Globe className="text-muted-foreground" />
              ) : (
                <FileText className="text-muted-foreground" />
              )}
              <span className="truncate" title={label}>
                {label}
              </span>
              <span className="ml-auto shrink-0 pl-2 text-xs text-muted-foreground uppercase">
                {site ? `${sources.length} pages` : sources[0].source_type}
              </span>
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
    <form onSubmit={submit} className="max-w-xl animate-in space-y-3 rounded-xl border bg-white p-4 duration-200 fade-in slide-in-from-bottom-2">
      <p className="text-sm font-medium">{title}</p>
      <div className="grid gap-2 sm:grid-cols-2">
        <Input name="name" placeholder="Name" aria-label="Name" required maxLength={100} />
        <Input name="email" type="email" placeholder="Email" aria-label="Email" required />
        <Input name="phone" type="tel" placeholder="Phone (optional)" aria-label="Phone (optional)" />
        <Input
          name="interest"
          placeholder="Interested in (optional)"
          aria-label="Interested in (optional)"
        />
      </div>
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

function MessageView({
  message: m,
  topicsOpen,
  onTopics,
}: {
  message: Message
  topicsOpen: boolean
  /** Absent when there is no graph to show for it. */
  onTopics?: () => void
}) {
  if (m.role === 'user') {
    return (
      <div className="flex flex-col items-end gap-1">
        <p className="max-w-[85%] rounded-2xl rounded-br-sm bg-neutral-900 px-3.5 py-2 text-sm whitespace-pre-wrap text-white">
          {m.text}
        </p>
        {m.scope && <span className="text-xs text-muted-foreground">{m.scope}</span>}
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
  // Only a real "not found" is greyed out.
  const plain = reply.intent === 'smalltalk' || reply.intent === 'general'
  return (
    <div className="space-y-3">
      <div
        className={cn('text-sm', !reply.found && !plain && 'text-muted-foreground')}
      >
        <Answer text={reply.answer} />
      </div>
      {reply.intent === 'general' && (
        <p className="text-xs text-muted-foreground">General answer, not from your documents</p>
      )}
      {reply.citations.length > 0 && <Citations citations={reply.citations} />}
      {onTopics && (
        <button
          onClick={onTopics}
          aria-expanded={topicsOpen}
          className="inline-flex items-center gap-1.5 rounded-md px-1.5 py-1 text-xs text-muted-foreground hover:bg-neutral-200 hover:text-foreground"
        >
          <Network className="size-3.5" /> {topicsOpen ? 'Hide topics' : 'Show topics'}
        </button>
      )}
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
        <div key={open} className="reveal">
          <blockquote className="rounded-lg border-l-2 border-neutral-900 bg-white px-3 py-2 text-xs leading-relaxed whitespace-pre-wrap text-neutral-700">
            {active.snippet ?? 'No preview available.'}
            {active.url && (
              <a href={active.url} target="_blank" rel="noreferrer" className="mt-1 block underline">
                Open page
              </a>
            )}
          </blockquote>
        </div>
      )}
    </div>
  )
}

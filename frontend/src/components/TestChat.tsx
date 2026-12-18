import { Bot, FileText, Loader2, RotateCcw, SendHorizontal, ShoppingCart } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent } from 'react'

import { Button } from '@/components/ui/button'
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Textarea } from '@/components/ui/textarea'
import { api, type ChatResponse, type Citation } from '@/lib/api'
import { cn } from '@/lib/utils'

type Message =
  | { role: 'user'; text: string }
  | { role: 'bot'; reply: ChatResponse }
  | { role: 'error'; text: string }

const SUGGESTIONS = ['What plans do you offer?', 'How much does it cost?', 'Do you offer refunds?']

/** Lets the owner try the public chat exactly as a visitor would. */
export function TestChat({ className }: { className?: string }) {
  const [messages, setMessages] = useState<Message[]>([])
  const [draft, setDraft] = useState('')
  const [busy, setBusy] = useState(false)
  const end = useRef<HTMLDivElement>(null)

  useEffect(() => {
    end.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
  }, [messages, busy])

  async function ask(text: string) {
    const question = text.trim()
    if (!question || busy) return
    setDraft('')
    setMessages((m) => [...m, { role: 'user', text: question }])
    setBusy(true)
    try {
      const reply = await api.chat(question)
      setMessages((m) => [...m, { role: 'bot', reply }])
    } catch (err) {
      setMessages((m) => [...m, { role: 'error', text: err instanceof Error ? err.message : 'Something went wrong.' }])
    } finally {
      setBusy(false)
    }
  }

  function submit(e: FormEvent) {
    e.preventDefault()
    ask(draft)
  }

  return (
    <Card className={cn('flex h-[640px] flex-col gap-0 py-0', className)}>
      <CardHeader className="border-b py-4">
        <CardTitle className="flex items-center gap-2">
          <span className="flex size-7 items-center justify-center rounded-full bg-neutral-900 text-white">
            <Bot className="size-4" />
          </span>
          Test your assistant
        </CardTitle>
        <CardDescription>Answers come only from your ready sources.</CardDescription>
        {messages.length > 0 && (
          <CardAction>
            <Button size="icon-sm" variant="ghost" aria-label="Clear chat" onClick={() => setMessages([])}>
              <RotateCcw />
            </Button>
          </CardAction>
        )}
      </CardHeader>

      <CardContent className="flex-1 space-y-4 overflow-y-auto py-4">
        {messages.length === 0 && (
          <div className="space-y-3 pt-6 text-center">
            <p className="text-sm text-muted-foreground">Ask something your documents cover.</p>
            <div className="flex flex-wrap justify-center gap-2">
              {SUGGESTIONS.map((s) => (
                <button
                  key={s}
                  onClick={() => ask(s)}
                  className="rounded-full border bg-white px-3 py-1 text-xs hover:bg-neutral-50"
                >
                  {s}
                </button>
              ))}
            </div>
          </div>
        )}
        {messages.map((m, i) => (
          <MessageView key={i} message={m} />
        ))}
        {busy && (
          <div className="flex items-center gap-2 text-sm text-muted-foreground">
            <Loader2 className="size-4 animate-spin" /> Searching your sources…
          </div>
        )}
        <div ref={end} />
      </CardContent>

      <form onSubmit={submit} className="flex items-end gap-2 border-t p-3">
        <Textarea
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
              e.preventDefault()
              ask(draft)
            }
          }}
          placeholder="Ask a question…"
          rows={1}
          maxLength={2000}
          className="max-h-32 min-h-9 resize-none"
          aria-label="Question"
        />
        <Button type="submit" size="icon" disabled={busy || !draft.trim()} aria-label="Send">
          <SendHorizontal />
        </Button>
      </form>
    </Card>
  )
}

function MessageView({ message: m }: { message: Message }) {
  if (m.role === 'user') {
    return (
      <div className="flex justify-end">
        <p className="max-w-[85%] rounded-2xl rounded-br-sm bg-neutral-900 px-3.5 py-2 text-sm whitespace-pre-wrap text-white">
          {m.text}
        </p>
      </div>
    )
  }
  if (m.role === 'error') {
    return <p className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{m.text}</p>
  }
  const { reply } = m
  return (
    <div className="max-w-[92%] space-y-2">
      <p
        className={cn(
          'rounded-2xl rounded-bl-sm border px-3.5 py-2 text-sm whitespace-pre-wrap',
          reply.found ? 'bg-white' : 'bg-neutral-50 text-muted-foreground',
        )}
      >
        {reply.answer}
      </p>
      {reply.citations.length > 0 && <Citations citations={reply.citations} />}
      {(reply.intent === 'buying' || !reply.found) && (
        <p className="flex items-center gap-1.5 text-xs text-amber-700">
          <ShoppingCart className="size-3.5" />
          {reply.intent === 'buying' ? 'Buying intent detected.' : 'Not in your sources.'} Visitors see
          the contact form here.
        </p>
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
        <blockquote className="rounded-lg border-l-2 border-neutral-900 bg-neutral-50 px-3 py-2 text-xs leading-relaxed whitespace-pre-wrap text-neutral-700">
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

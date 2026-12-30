import { Loader2 } from 'lucide-react'
import { useState, type FormEvent, type ReactNode } from 'react'

import { PageHeader } from '@/components/Shell'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { Textarea } from '@/components/ui/textarea'
import { useAssistant, useSaveAssistant } from '@/hooks/queries'
import type { AssistantSettings } from '@/lib/api'
import { cn } from '@/lib/utils'

const TONES: { id: AssistantSettings['tone']; label: string; example: string }[] = [
  { id: 'friendly', label: 'Friendly', example: '“Sure! The meeting starts at 10 am.”' },
  { id: 'formal', label: 'Formal', example: '“The meeting begins at 10:00 am.”' },
  { id: 'brief', label: 'Short', example: '“10 am.”' },
]
const GREETINGS = [
  'Hello! How can I help you today?',
  'Welcome! Ask me anything about these documents.',
  'Hi there! What would you like to know?',
  'Good to see you! Type a question to get started.',
]
const FALLBACKS = [
  "Sorry, I couldn't find that in the documents. Could you ask it in another way?",
  "I don't have that information yet. Please leave your details and we'll get back to you.",
  "That isn't covered in my documents. Try asking about another topic.",
  "I'm not sure about that one, and I don't want to guess. Please check with the team.",
]
// NOT_FOUND_ANSWER on the server.
const USUAL_FALLBACK =
  "I couldn't find that in the information I have. Please leave your contact details and our team will get back to you."
const STARTERS = 4
const MAX_INSTRUCTIONS = 1000

/** How the assistant talks. Everyone signed in has their own settings. */
export function SettingsScreen() {
  const saved = useAssistant()
  return (
    <>
      <PageHeader title="Settings" description="Choose how your assistant talks. This applies only to your own chats." />
      {saved.data ? (
        <SettingsForm saved={saved.data} />
      ) : saved.isError ? (
        <p className="text-sm text-destructive">{saved.error.message}</p>
      ) : (
        <Skeleton className="h-[70vh]" />
      )}
    </>
  )
}

function SettingsForm({ saved }: { saved: AssistantSettings }) {
  const save = useSaveAssistant()
  const [form, setForm] = useState(saved)
  const starters = Array.from({ length: STARTERS }, (_, i) => form.starter_questions[i] ?? '')
  const filled = (s: AssistantSettings) => JSON.stringify({ ...s, starter_questions: s.starter_questions.filter((q) => q.trim()) })
  const changed = filled(form) !== filled(saved)

  function submit(e: FormEvent) {
    e.preventDefault()
    save.mutate(form, { onSuccess: setForm })
  }

  return (
    <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_380px]">
      <form onSubmit={submit} className="space-y-4">
        <Section title="About your assistant" description="Who it speaks for, and how it sounds.">
          <Field id="business" label="Name" hint="A company, a school, a team or just you.">
            <Input
              id="business"
              value={form.business_name}
              onChange={(e) => setForm({ ...form, business_name: e.target.value })}
              placeholder="Your name or organization"
              maxLength={80}
            />
          </Field>
          <fieldset className="space-y-2">
            <legend className="text-sm font-medium">Tone</legend>
            <div className="grid gap-2 sm:grid-cols-3">
              {TONES.map((t) => (
                <label
                  key={t.id}
                  className={cn(
                    'cursor-pointer rounded-lg border px-3 py-2.5 transition-colors has-focus-visible:ring-3 has-focus-visible:ring-ring/50',
                    form.tone === t.id ? 'tile-on' : 'tile hover:border-neutral-500',
                  )}
                >
                  <input
                    type="radio"
                    name="tone"
                    className="sr-only"
                    checked={form.tone === t.id}
                    onChange={() => setForm({ ...form, tone: t.id })}
                  />
                  <span className="block text-sm font-medium">{t.label}</span>
                  <span className="block text-xs text-muted-foreground">{t.example}</span>
                </label>
              ))}
            </div>
          </fieldset>
        </Section>

        <Section title="Greeting message" description="Opens a new chat, and answers a hello. Leave empty for the usual one.">
          <Textarea
            aria-label="Greeting message"
            value={form.greeting}
            onChange={(e) => setForm({ ...form, greeting: e.target.value })}
            placeholder="Pick one below or write your own"
            maxLength={200}
          />
          <Suggestions
            label="Suggested greetings"
            options={GREETINGS}
            value={form.greeting}
            onPick={(greeting) => setForm({ ...form, greeting })}
          />
        </Section>

        <Section title="Starter questions" description="Cards in a new chat. Leave empty to get suggestions from your documents.">
          <div className="grid gap-2 sm:grid-cols-2">
            {starters.map((q, i) => (
              <Input
                key={i}
                aria-label={`Starter question ${i + 1}`}
                value={q}
                onChange={(e) =>
                  setForm({ ...form, starter_questions: starters.map((old, n) => (n === i ? e.target.value : old)) })
                }
                placeholder={i === 0 ? 'What is this document about?' : `Question ${i + 1} (optional)`}
                maxLength={150}
              />
            ))}
          </div>
        </Section>

        <Section title="Fallback message" description="Said when your documents don't have the answer. Leave empty for the usual one.">
          <Textarea
            aria-label="Fallback message"
            value={form.fallback}
            onChange={(e) => setForm({ ...form, fallback: e.target.value })}
            placeholder="Pick one below or write your own"
            maxLength={400}
          />
          <Suggestions
            label="Suggested fallback messages"
            options={FALLBACKS}
            value={form.fallback}
            onPick={(fallback) => setForm({ ...form, fallback })}
          />
        </Section>

        <Section title="Own instructions" description="What to mention or avoid. Answers still come only from your knowledge.">
          <Textarea
            aria-label="Own instructions"
            value={form.instructions}
            onChange={(e) => setForm({ ...form, instructions: e.target.value })}
            placeholder="Use simple words and give a short example."
            maxLength={MAX_INSTRUCTIONS}
            className="min-h-28"
          />
          <p className="text-right text-xs text-muted-foreground tabular-nums">
            {form.instructions.length} / {MAX_INSTRUCTIONS}
          </p>
        </Section>

        {/* Always in reach, however far they have scrolled. */}
        {changed && (
          <div className="sticky bottom-4 z-10 flex animate-in items-center gap-2 rounded-xl border bg-white p-3 shadow-lg duration-200 fade-in slide-in-from-bottom-2">
            <p role="status" className="mr-auto text-sm">
              Unsaved changes
            </p>
            <Button type="button" variant="ghost" disabled={save.isPending} onClick={() => setForm(saved)}>
              Undo
            </Button>
            <Button type="submit" disabled={save.isPending}>
              {save.isPending && <Loader2 className="animate-spin" />} Save
            </Button>
          </div>
        )}
      </form>
      <Preview form={form} />
    </div>
  )
}

function Section({ title, description, children }: { title: string; description: string; children: ReactNode }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>
          <h2>{title}</h2>
        </CardTitle>
        <CardDescription>{description}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">{children}</CardContent>
    </Card>
  )
}

/** What a chat will look like, while they type. Stays in view on large screens. */
function Preview({ form }: { form: AssistantSettings }) {
  const starters = form.starter_questions.filter((q) => q.trim())
  const tone = TONES.find((t) => t.id === form.tone)
  return (
    <aside aria-label="Preview" className="sticky top-5 hidden lg:block">
      <Card className="max-h-[calc(100svh-2.5rem)]">
        <CardHeader>
          <CardTitle>Preview</CardTitle>
          <CardDescription>An example of how your chat will look.</CardDescription>
        </CardHeader>
        <CardContent className="min-h-0 space-y-6 overflow-y-auto pb-2">
          <Example label="New chat">
            <p className="text-center text-base font-semibold break-words whitespace-pre-wrap">{form.greeting.trim() || 'Good morning'}</p>
            <div className="grid gap-2.5">
              {(starters.length ? starters : ['What is it about?', 'Main topics']).map((q, i) => (
                <span key={i} className="tile min-w-0 rounded-lg border px-3 py-2 text-xs font-medium break-words">
                  {q}
                </span>
              ))}
            </div>
          </Example>
          <Example label="An answer, in your tone">
            <Exchange question="When does the meeting start?" answer={tone?.example.replace(/[“”]/g, '') ?? ''} />
          </Example>
          <Example label="When there is no answer">
            <Exchange question="Something not in your documents" answer={form.fallback.trim() || USUAL_FALLBACK} />
          </Example>
        </CardContent>
      </Card>
    </aside>
  )
}

function Example({ label, children }: { label: string; children: ReactNode }) {
  return (
    <section className="space-y-2">
      <h3 className="text-xs font-medium text-muted-foreground">{label}</h3>
      <div className="space-y-4 rounded-xl border bg-linear-to-br from-[#f7f8fb] to-[#e8ebf3] p-4">{children}</div>
    </section>
  )
}

function Exchange({ question, answer }: { question: string; answer: string }) {
  return (
    <div className="space-y-4 text-sm">
      <p className="ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-sm bg-neutral-900 px-3.5 py-2 text-white">{question}</p>
      <p className="leading-relaxed break-words whitespace-pre-wrap">{answer}</p>
    </div>
  )
}

/** Ready-made messages: a click puts one in the box above, where it can be changed. */
function Suggestions({
  label,
  options,
  value,
  onPick,
}: {
  label: string
  options: string[]
  value: string
  onPick: (text: string) => void
}) {
  return (
    <div role="group" aria-label={label} className="grid gap-2 sm:grid-cols-2">
      {options.map((text) => {
        const picked = value.trim() === text
        return (
          <button
            key={text}
            type="button"
            aria-pressed={picked}
            onClick={() => onPick(text)}
            className={cn(
              'rounded-lg border px-3 py-2 text-left text-xs transition-colors outline-none focus-visible:ring-3 focus-visible:ring-ring/50',
              picked ? 'tile-on' : 'tile text-neutral-700 hover:border-neutral-500 hover:text-neutral-900',
            )}
          >
            {text}
          </button>
        )
      })}
    </div>
  )
}

function Field({ id, label, hint, children }: { id: string; label: string; hint: string; children: ReactNode }) {
  return (
    <div className="space-y-2">
      <Label htmlFor={id}>{label}</Label>
      {children}
      <p className="text-xs text-muted-foreground">{hint}</p>
    </div>
  )
}

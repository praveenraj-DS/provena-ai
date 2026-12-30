import { Loader2 } from 'lucide-react'
import { useState, type FormEvent, type ReactNode } from 'react'

import { PageHeader } from '@/components/Shell'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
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
        <Skeleton className="h-96" />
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
    <Card>
      <CardContent>
        <form onSubmit={submit} className="space-y-5">
          <div className="grid gap-x-10 gap-y-5 lg:grid-cols-2">
            <div className="space-y-5">
              <Field id="business" label="Name" hint="Who your assistant speaks for: a company, a school, a team or just you.">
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
                        'cursor-pointer rounded-lg border px-3 py-2 transition-colors has-focus-visible:ring-3 has-focus-visible:ring-ring/50',
                        form.tone === t.id ? 'border-neutral-900 bg-neutral-50' : 'hover:border-neutral-400',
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

              <Field
                id="starter-0"
                label="Starter questions"
                hint="Buttons in a new chat. Leave empty to get suggestions from your documents."
              >
                <div className="grid gap-2 sm:grid-cols-2">
                  {starters.map((q, i) => (
                    <Input
                      key={i}
                      id={`starter-${i}`}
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
              </Field>

              <Field
                id="instructions"
                label="Own instructions"
                hint={`What to mention or avoid. Answers still come only from your knowledge. ${form.instructions.length} / ${MAX_INSTRUCTIONS}`}
              >
                <Textarea
                  id="instructions"
                  value={form.instructions}
                  onChange={(e) => setForm({ ...form, instructions: e.target.value })}
                  placeholder="Use simple words and give a short example."
                  maxLength={MAX_INSTRUCTIONS}
                  className="min-h-20"
                />
              </Field>
            </div>
            <div className="space-y-5">
              <Field
                id="greeting"
                label="Greeting message"
                hint="Opens a new chat, and answers a hello. Leave empty for the usual one."
              >
                <Textarea
                  id="greeting"
                  value={form.greeting}
                  onChange={(e) => setForm({ ...form, greeting: e.target.value })}
                  placeholder="Hello! Ask me anything about these documents."
                  maxLength={200}
                  className="min-h-14"
                />
                <Suggestions
                  label="Suggested greetings"
                  options={GREETINGS}
                  value={form.greeting}
                  onPick={(greeting) => setForm({ ...form, greeting })}
                />
              </Field>

              <Field
                id="fallback"
                label="Fallback message"
                hint="Said when your documents don't have the answer. Leave empty for the usual one."
              >
                <Textarea
                  id="fallback"
                  value={form.fallback}
                  onChange={(e) => setForm({ ...form, fallback: e.target.value })}
                  placeholder="Sorry, I don't have that information. Please try asking in another way."
                  maxLength={400}
                  className="min-h-14"
                />
                <Suggestions
                  label="Suggested fallback messages"
                  options={FALLBACKS}
                  value={form.fallback}
                  onPick={(fallback) => setForm({ ...form, fallback })}
                />
              </Field>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <Button type="submit" disabled={!changed || save.isPending}>
              {save.isPending && <Loader2 className="animate-spin" />} Save
            </Button>
            {changed && <span className="text-xs text-muted-foreground">You have unsaved changes.</span>}
          </div>
        </form>
      </CardContent>
    </Card>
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
              picked ? 'border-neutral-900 bg-neutral-50' : 'text-neutral-600 hover:border-neutral-400 hover:text-neutral-900',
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

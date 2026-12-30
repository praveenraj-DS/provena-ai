import { Loader2, MessageCircleQuestion, Pencil, Plus, Trash2, X } from 'lucide-react'
import { useState, type FormEvent } from 'react'

import { PageHeader } from '@/components/Shell'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { Textarea } from '@/components/ui/textarea'
import { useAnswers, useDeleteAnswer, useDismissQuestion, useSaveAnswer } from '@/hooks/queries'
import type { MissingQuestion, QuickAnswer } from '@/lib/api'
import { timeAgo } from '@/lib/format'

/** Questions the documents could not answer, and the answers typed for them. */
export function AnswersScreen() {
  const answers = useAnswers()
  const [open, setOpen] = useState<string | null>(null) // the row being answered or changed
  const close = () => setOpen(null)

  return (
    <>
      <PageHeader
        title="Answers"
        description="See what your assistant could not answer, and teach it the answer."
        actions={
          <Button onClick={() => setOpen('new')}>
            <Plus /> Add an answer
          </Button>
        }
      />
      {open === 'new' && (
        <Card className="mb-4 animate-in duration-200 fade-in slide-in-from-top-2">
          <CardHeader>
            <CardTitle>New answer</CardTitle>
          </CardHeader>
          <CardContent>
            <AnswerForm onClose={close} />
          </CardContent>
        </Card>
      )}
      {answers.isError && !answers.data ? (
        <p className="text-sm text-destructive">{answers.error.message}</p>
      ) : !answers.data ? (
        <Skeleton className="h-40" />
      ) : (
        <div className="grid items-start gap-4 xl:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle>Questions without an answer</CardTitle>
              <CardDescription>
                Most asked first. A question leaves this list once it is answered, or after 90 days.
              </CardDescription>
            </CardHeader>
            <CardContent>
              {answers.data.missing.length === 0 ? (
                <Empty>Nothing here. When your documents can&apos;t answer a question, it shows up in this list.</Empty>
              ) : (
                <ul className="divide-y">
                  {answers.data.missing.map((q) => (
                    <MissingRow key={q.id} item={q} open={open === q.id} onOpen={() => setOpen(q.id)} onClose={close} />
                  ))}
                </ul>
              )}
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>Your quick answers</CardTitle>
              <CardDescription>The chat uses these together with your documents.</CardDescription>
            </CardHeader>
            <CardContent>
              {answers.data.quick.length === 0 ? (
                <Empty>No quick answers yet.</Empty>
              ) : (
                <ul className="divide-y">
                  {answers.data.quick.map((a) => (
                    <QuickRow key={a.id} item={a} open={open === a.id} onOpen={() => setOpen(a.id)} onClose={close} />
                  ))}
                </ul>
              )}
            </CardContent>
          </Card>
        </div>
      )}
    </>
  )
}

interface RowProps {
  open: boolean
  onOpen: () => void
  onClose: () => void
}

function MissingRow({ item, open, onOpen, onClose }: RowProps & { item: MissingQuestion }) {
  const dismiss = useDismissQuestion()
  return (
    <li className="space-y-3 py-3 first:pt-0 last:pb-0">
      <div className="flex flex-wrap items-center gap-2">
        <div className="min-w-48 flex-1">
          <p className="text-sm font-medium break-words">{item.question}</p>
          <p className="text-xs break-words text-muted-foreground">
            Asked {item.times === 1 ? 'once' : `${item.times} times`} · {timeAgo(item.last_asked)}
            {item.about && ` · after “${item.about}”`}
          </p>
        </div>
        {!open && (
          <>
            <Button size="sm" variant="outline" onClick={onOpen}>
              Answer
            </Button>
            <Button
              size="icon-sm"
              variant="ghost"
              title="Remove from the list"
              aria-label={`Remove “${item.question}” from the list`}
              disabled={dismiss.isPending}
              onClick={() => dismiss.mutate(item.id)}
            >
              <X />
            </Button>
          </>
        )}
      </div>
      {open && (
        <AnswerForm
          question={item.question}
          missingId={item.id}
          hint={item.about ? 'This was a follow-up. Write the question in full, so it makes sense alone.' : undefined}
          onClose={onClose}
        />
      )}
    </li>
  )
}

function QuickRow({ item, open, onOpen, onClose }: RowProps & { item: QuickAnswer }) {
  const [confirming, setConfirming] = useState(false)
  const del = useDeleteAnswer()
  if (open) {
    return (
      <li className="py-3 first:pt-0 last:pb-0">
        <AnswerForm id={item.id} question={item.question} answer={item.answer} onClose={onClose} />
      </li>
    )
  }
  return (
    <li className="flex flex-wrap items-start gap-2 py-3 first:pt-0 last:pb-0">
      <div className="min-w-48 flex-1">
        <p className="text-sm font-medium break-words">{item.question}</p>
        <p className="mt-0.5 text-sm break-words whitespace-pre-wrap text-muted-foreground">{item.answer}</p>
      </div>
      {confirming ? (
        <>
          <Button size="sm" variant="destructive" disabled={del.isPending} onClick={() => del.mutate(item.id)}>
            {del.isPending ? <Loader2 className="animate-spin" /> : 'Delete'}
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setConfirming(false)}>
            Cancel
          </Button>
        </>
      ) : (
        <>
          <Button size="icon-sm" variant="ghost" aria-label={`Change “${item.question}”`} onClick={onOpen}>
            <Pencil />
          </Button>
          <Button size="icon-sm" variant="ghost" aria-label={`Delete “${item.question}”`} onClick={() => setConfirming(true)}>
            <Trash2 />
          </Button>
        </>
      )}
    </li>
  )
}

function AnswerForm({
  id,
  question = '',
  answer = '',
  missingId,
  hint,
  onClose,
}: {
  /** The quick answer being changed; absent for a new one. */
  id?: string
  question?: string
  answer?: string
  missingId?: string
  hint?: string
  onClose: () => void
}) {
  const save = useSaveAnswer()

  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const data = new FormData(e.currentTarget)
    save.mutate(
      { id, question: String(data.get('question')), answer: String(data.get('answer')), missing_id: missingId },
      { onSuccess: onClose },
    )
  }

  return (
    <form onSubmit={submit} className="animate-in space-y-3 duration-200 fade-in">
      <div className="space-y-1.5">
        <Label htmlFor="question">Question</Label>
        <Input
          id="question"
          name="question"
          defaultValue={question}
          placeholder="What are the office hours?"
          required
          minLength={3}
          maxLength={300}
          autoFocus={!question}
        />
        {hint && <p className="text-xs text-amber-700">{hint}</p>}
      </div>
      <div className="space-y-1.5">
        <Label htmlFor="answer">Answer</Label>
        <Textarea
          id="answer"
          name="answer"
          defaultValue={answer}
          placeholder="Monday to Friday, 9 am to 5 pm."
          required
          maxLength={2000}
          autoFocus={Boolean(question)}
        />
      </div>
      <div className="flex gap-2">
        <Button type="submit" size="sm" disabled={save.isPending}>
          {save.isPending && <Loader2 className="animate-spin" />} Save answer
        </Button>
        <Button type="button" size="sm" variant="ghost" onClick={onClose}>
          Cancel
        </Button>
      </div>
    </form>
  )
}

function Empty({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-1.5 rounded-lg border border-dashed p-5 text-center text-sm text-muted-foreground">
      <MessageCircleQuestion className="size-5" />
      <p>{children}</p>
    </div>
  )
}

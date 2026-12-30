import { AlertCircle, CheckCircle2, FileText, Flame, Loader2, UserPlus, Users } from 'lucide-react'
import type { ReactNode } from 'react'

import { PageHeader } from '@/components/Shell'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { useLeads, useSources, useUsage } from '@/hooks/queries'
import type { Lead, Source, UsageReport } from '@/lib/api'
import { dollars, HOT_SCORE, isThisWeek, seconds, timeAgo } from '@/lib/format'
import { cn } from '@/lib/utils'

export function HomeScreen() {
  const sources = useSources()
  const leads = useLeads()

  const all = sources.data ?? []
  const ready = all.filter((s) => s.status === 'ready')
  const chunks = ready.reduce((n, s) => n + s.chunk_count, 0)
  const leadList = leads.data ?? []
  const weekLeads = leadList.filter((l) => isThisWeek(l.created_at)).length
  const hot = leadList.filter((l) => l.score >= HOT_SCORE).length
  // A failed load must not look like "no sources, no leads".
  const error = (!sources.data && sources.error) || (!leads.data && leads.error)
  const loading = sources.isPending || leads.isPending || Boolean(error)

  const usage = useUsage().data // null for anyone but the main account

  return (
    <>
      <PageHeader
        title="Home"
        description="How your assistant is doing at a glance."
        actions={
          <Button asChild>
            <a href="#/knowledge">
              <FileText /> Add knowledge
            </a>
          </Button>
        }
      />

      <div className="grid gap-4 sm:grid-cols-3">
        <Stat
          label="Sources ready"
          icon={<FileText className="size-4" />}
          loading={loading}
          value={ready.length}
          note={`${chunks} chunks searchable${all.length > ready.length ? ` · ${all.length - ready.length} not ready` : ''}`}
        />
        <Stat
          label="Leads this week"
          icon={<Users className="size-4" />}
          loading={loading}
          value={weekLeads}
          note={`${leadList.length} in total`}
        />
        <Stat
          label="Hot leads"
          icon={<Flame className="size-4" />}
          loading={loading}
          value={hot}
          note={`Score ${HOT_SCORE} or more`}
          href="#/leads"
        />
      </div>

      <div className={cn('mt-4 grid items-start gap-4', usage && 'lg:grid-cols-[minmax(0,1fr)_380px]')}>
        <Card>
          <CardHeader>
            <CardTitle>Recent activity</CardTitle>
            <CardDescription>New sources and leads, newest first.</CardDescription>
          </CardHeader>
          <CardContent>
            {error ? (
              <p className="text-sm text-destructive">{error.message}</p>
            ) : loading ? (
              <div className="space-y-3">
                {[0, 1, 2].map((i) => (
                  <Skeleton key={i} className="h-10" />
                ))}
              </div>
            ) : (
              <Activity sources={all} leads={leadList} />
            )}
          </CardContent>
        </Card>
        {usage && <ChatUsage usage={usage} />}
      </div>
    </>
  )
}

/** Time and cost of everyone's chats: numbers only, never what was asked. */
function ChatUsage({ usage: u }: { usage: UsageReport }) {
  const share = u.requests_per_day ? Math.min(1, u.requests_today / u.requests_per_day) : 0
  return (
    <Card>
      <CardHeader>
        <CardTitle>Chat usage</CardTitle>
        <CardDescription>This month, everyone together. Only you see this.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-5">
        <dl className="grid grid-cols-3 gap-2 text-center">
          {[
            ['Questions', u.questions.toLocaleString()],
            ['Average time', u.questions ? seconds(u.average_ms) : '–'],
            ['Est. cost', dollars(u.cost)],
          ].map(([label, value]) => (
            <div key={label} className="tile flex flex-col-reverse rounded-lg border px-1 py-2.5">
              <dt className="text-xs text-muted-foreground">{label}</dt>
              <dd className="text-sm font-semibold tabular-nums">{value}</dd>
            </div>
          ))}
        </dl>
        <div className="space-y-2">
          <p className="flex justify-between gap-3 text-xs">
            <span className="text-muted-foreground">AI requests today, chat and graphs</span>
            <span className="font-medium tabular-nums">
              {u.requests_today}
              {u.requests_per_day > 0 && ` of ${u.requests_per_day}`}
            </span>
          </p>
          {u.requests_per_day > 0 && (
            <div aria-hidden className="h-2 overflow-hidden rounded-full bg-neutral-200">
              <div
                className={cn('h-full rounded-full', share >= 0.9 ? 'bg-red-500' : share >= 0.7 ? 'bg-amber-400' : 'bg-emerald-500')}
                style={{ width: `${share * 100}%` }}
              />
            </div>
          )}
        </div>
        {u.people.length > 0 && (
          <section>
            <h3 className="mb-1 text-xs font-medium text-muted-foreground">By person</h3>
            <ul className="max-h-52 divide-y overflow-y-auto">
              {u.people.map((p) => (
                <li key={p.owner ?? ''} className="flex items-center gap-3 py-2 text-sm">
                  <span className="min-w-0 flex-1 truncate" title={p.owner ?? undefined}>
                    {p.owner ?? 'You'}
                  </span>
                  <span className="shrink-0 text-xs text-muted-foreground tabular-nums">
                    {p.questions} {p.questions === 1 ? 'question' : 'questions'}
                  </span>
                  <span className="w-20 shrink-0 text-right text-xs font-medium tabular-nums">{dollars(p.cost)}</span>
                </li>
              ))}
            </ul>
          </section>
        )}
        <p className="text-xs leading-relaxed text-muted-foreground">
          The cost is an estimate for chats only. Building graphs is not included.
        </p>
      </CardContent>
    </Card>
  )
}

function Stat({
  label,
  icon,
  value,
  note,
  loading,
  href,
}: {
  label: string
  icon: ReactNode
  value: number
  note: string
  loading: boolean
  href?: string
}) {
  const body = (
    <Card size="sm" className="h-full transition-shadow hover:shadow-sm">
      <CardContent className="flex items-center gap-3">
        <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-neutral-100 text-neutral-700">
          {icon}
        </span>
        <div className="min-w-0 flex-1">
          <p className="text-sm font-medium">{label}</p>
          <p className="text-xs text-muted-foreground">{loading ? '\u00a0' : note}</p>
        </div>
        {loading ? (
          <Skeleton className="h-8 w-10" />
        ) : (
          <p className="text-2xl font-semibold tabular-nums">{value}</p>
        )}
      </CardContent>
    </Card>
  )
  return href ? <a href={href}>{body}</a> : body
}

type Event = { at: string; icon: ReactNode; text: ReactNode; sub?: string }

function Activity({ sources, leads }: { sources: Source[]; leads: Lead[] }) {
  const events: Event[] = [
    ...sources.map((s): Event => ({
      at: s.updated_at,
      icon:
        s.status === 'ready' ? (
          <CheckCircle2 className="size-4 text-emerald-600" />
        ) : s.status === 'failed' ? (
          <AlertCircle className="size-4 text-red-600" />
        ) : (
          <Loader2 className="size-4 animate-spin text-amber-600" />
        ),
      text: (
        <>
          <span className="font-medium">{s.doc_name}</span>{' '}
          {s.status === 'ready'
            ? `indexed · ${s.chunk_count} chunks`
            : s.status === 'failed'
              ? 'failed'
              : 'processing…'}
        </>
      ),
      sub: s.status === 'failed' ? (s.error ?? undefined) : undefined,
    })),
    ...leads.map((l): Event => ({
      at: l.created_at,
      icon: <UserPlus className="size-4 text-sky-600" />,
      text: (
        <>
          New lead <span className="font-medium">{l.name}</span> · score {l.score}
        </>
      ),
      sub: l.interest ?? undefined,
    })),
  ]
    .sort((a, b) => b.at.localeCompare(a.at))
    .slice(0, 8)

  if (events.length === 0) {
    return (
      <div className="rounded-lg border border-dashed p-5 text-center text-sm text-muted-foreground">
        Nothing yet. Start by{' '}
        <a href="#/knowledge" className="font-medium text-foreground underline underline-offset-4">
          adding your first document
        </a>
        .
      </div>
    )
  }

  return (
    <ul className="divide-y">
      {events.map((e, i) => (
        <li key={i} className="flex items-start gap-3 py-2.5 first:pt-0 last:pb-0">
          <span className="mt-0.5">{e.icon}</span>
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm">{e.text}</p>
            {e.sub && <p className="truncate text-xs text-muted-foreground">{e.sub}</p>}
          </div>
          <span className="shrink-0 text-xs text-muted-foreground">{timeAgo(e.at)}</span>
        </li>
      ))}
    </ul>
  )
}

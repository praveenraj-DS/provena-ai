import { AlertCircle, CheckCircle2, FileText, Flame, Loader2, UserPlus, Users } from 'lucide-react'
import type { ReactNode } from 'react'

import { PageHeader } from '@/components/Shell'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { useLeads, useSources } from '@/hooks/queries'
import type { Lead, Source } from '@/lib/api'
import { HOT_SCORE, isThisWeek, timeAgo } from '@/lib/format'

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

      <div className="mt-4">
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
      </div>
    </>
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

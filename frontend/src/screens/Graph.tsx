import { ChevronDown, Loader2, Network, RefreshCw, Search } from 'lucide-react'
import { lazy, Suspense, useState } from 'react'

import { GraphLegend } from '@/components/GraphLegend'
import { PageHeader } from '@/components/Shell'
import { TopicPanel } from '@/components/TopicPanel'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { useBuildGraph, useGraph, useGraphSources } from '@/hooks/queries'
import type { Graph, GraphOverview, SourceGraph } from '@/lib/api'
import { shortDate } from '@/lib/format'
import { kindOf } from '@/lib/graphView'
import { shortName } from '@/lib/sites'
import { cn } from '@/lib/utils'

// The drawing library is large, so it loads only when this screen is opened.
const GraphCanvas = lazy(() => import('@/components/GraphCanvas'))

export function GraphScreen() {
  const overview = useGraphSources()
  const [sourceId, setSourceId] = useState<string | null>(null)
  const sources = overview.data?.sources ?? []
  const anyBuilt = sources.some((s) => s.built_at)
  const built = sources.filter((s) => s.status === 'ready').length
  // Folded once every graph is built, to leave the room to the drawing.
  const [chosen, setChosen] = useState<boolean | null>(null)
  const listOpen = chosen ?? built < sources.length

  return (
    // On a large screen the drawing takes what is left of the window.
    <div className="flex flex-col lg:h-[calc(100svh-2.5rem)]">
      <PageHeader
        title="Graph"
        description="The topics in your documents and how they are linked. Click a circle or a relationship to see the text behind it."
        actions={
          sources.length > 0 && overview.data?.configured ? (
            <Button size="sm" variant="outline" aria-expanded={listOpen} onClick={() => setChosen(!listOpen)}>
              {built} of {sources.length} documents have a graph
              <ChevronDown className={cn('transition-transform', listOpen && 'rotate-180')} />
            </Button>
          ) : undefined
        }
      />
      {overview.isPending ? (
        <Skeleton className="h-64" />
      ) : overview.isError && !overview.data ? (
        <p className="text-sm text-destructive">{overview.error.message}</p>
      ) : !overview.data.configured ? (
        <Empty>The graph is not available right now.</Empty>
      ) : sources.length === 0 ? (
        <Empty>No documents yet. Add one under Knowledge first.</Empty>
      ) : (
        <div className="flex min-h-0 flex-1 flex-col gap-4">
          {listOpen && <BuildCard overview={overview.data} />}
          {anyBuilt && (
            <Explorer
              // A new choice or a rebuilt graph starts with nothing selected.
              key={`${sourceId}:${sources.map((s) => s.built_at).join()}`}
              sources={sources.filter((s) => s.built_at)}
              sourceId={sourceId}
              onSource={setSourceId}
            />
          )}
        </div>
      )}
    </div>
  )
}

function Empty({ children }: { children: React.ReactNode }) {
  return (
    <div className="rounded-lg border border-dashed bg-white p-5 text-center text-sm text-muted-foreground">
      {children}
    </div>
  )
}

function BuildCard({ overview }: { overview: GraphOverview }) {
  const { sources, auto_limit: limit, auto_left: left } = overview
  return (
    <Card size="sm" className="shrink-0 animate-in duration-200 fade-in slide-in-from-top-2">
      <CardHeader>
        <CardTitle>Documents</CardTitle>
        {limit > 0 && (
          <CardDescription>
            New documents get a graph by themselves, up to {limit} AI requests a day so the chat keeps working.{' '}
            {left > 0 ? `${left} left today.` : "Today's are used: build the others here, or wait until tomorrow for new ones."}
          </CardDescription>
        )}
      </CardHeader>
      <CardContent className="max-h-40 divide-y overflow-y-auto">
        {sources.map((s) => (
          <BuildRow key={s.source_id} source={s} />
        ))}
      </CardContent>
    </Card>
  )
}

function BuildRow({ source: s }: { source: SourceGraph }) {
  const build = useBuildGraph()
  const [confirming, setConfirming] = useState(false)
  const left = s.status === 'failed' ? s.requests - s.done : s.requests

  return (
    <div className="flex flex-wrap items-center justify-between gap-3 py-2 first:pt-0 last:pb-0">
      <div className="min-w-0">
        <p className="truncate text-sm font-medium">{s.doc_name}</p>
        <p className={cn('text-xs', s.status === 'failed' ? 'text-destructive' : 'text-muted-foreground')}>
          {s.status === 'building'
            ? `Reading part ${Math.min(s.done + 1, s.requests)} of ${s.requests}. You can leave this page.`
            : s.status === 'waiting'
              ? 'Its graph comes next. You can leave this page.'
              : s.status === 'failed'
                ? `Stopped after ${s.done} of ${s.requests} parts: ${s.error}`
                : s.built_at
                  ? `Graph built ${shortDate(s.built_at)}`
                  : 'No graph yet'}
        </p>
      </div>
      {s.status === 'building' || s.status === 'waiting' ? (
        <Loader2 className="size-4 animate-spin text-muted-foreground" aria-label={s.status === 'building' ? 'Building' : 'Waiting'} />
      ) : confirming ? (
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs text-muted-foreground">
            Uses about {left} AI {left === 1 ? 'request' : 'requests'}, shared with chat questions.
          </span>
          <Button
            size="sm"
            disabled={build.isPending}
            onClick={() => build.mutate(s.source_id, { onSettled: () => setConfirming(false) })}
          >
            {build.isPending && <Loader2 className="animate-spin" />} Start
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setConfirming(false)}>
            Cancel
          </Button>
        </div>
      ) : (
        <Button size="sm" variant={s.built_at ? 'outline' : 'default'} onClick={() => setConfirming(true)}>
          {s.built_at ? <RefreshCw /> : <Network />}
          {s.status === 'failed' ? 'Continue' : s.built_at ? 'Rebuild' : 'Build graph'}
        </Button>
      )}
    </div>
  )
}

function Explorer({
  sources,
  sourceId,
  onSource,
}: {
  sources: SourceGraph[]
  sourceId: string | null
  onSource: (id: string | null) => void
}) {
  const graph = useGraph(sourceId)
  const [selected, setSelected] = useState<string | null>(null)
  const [linked, setLinked] = useState<string | null>(null)
  const [start] = useState(() => (window.matchMedia('(min-width: 640px)').matches ? 12 : 7))
  const select = (key: string | null, other?: string) => {
    setSelected(key)
    setLinked(other ?? null)
  }

  if (graph.isPending) return <Skeleton className="min-h-80 flex-1" />
  if (graph.isError && !graph.data) return <p className="text-sm text-destructive">{graph.error.message}</p>
  const { nodes, edges, total_nodes: total } = graph.data
  if (nodes.length === 0 && sources.length === 1) return <Empty>No topics were found in this document.</Empty>

  return (
    <div className="grid min-h-0 flex-1 gap-4 lg:min-h-96 lg:grid-cols-[minmax(0,1fr)_320px] lg:grid-rows-[minmax(0,1fr)]">
      <section className="flex min-w-0 flex-col overflow-hidden rounded-xl bg-white shadow-sm ring-1 ring-foreground/10">
        <header className="flex flex-wrap items-center gap-x-3 gap-y-2 border-b px-4 py-2.5">
          <Network className="size-4 shrink-0" />
          {sources.length > 1 ? (
            <select
              aria-label="Document"
              value={sourceId ?? ''}
              onChange={(e) => onSource(e.target.value || null)}
              className="h-8 max-w-60 min-w-0 rounded-lg border bg-white px-2 text-sm font-medium"
            >
              <option value="">All documents</option>
              {sources.map((s) => (
                <option key={s.source_id} value={s.source_id}>
                  {shortName(s.doc_name)}
                </option>
              ))}
            </select>
          ) : (
            <h2 className="min-w-0 truncate text-sm font-semibold">{shortName(sources[0].doc_name)}</h2>
          )}
          <p className="text-xs text-muted-foreground sm:ml-auto">
            {total > nodes.length ? `${nodes.length} best connected of ${total} topics` : `${nodes.length} topics`} ·{' '}
            {edges.length} links
          </p>
        </header>
        {nodes.length === 0 ? (
          <p className="p-10 text-center text-sm text-muted-foreground">No topics were found in this document.</p>
        ) : (
          <>
            <div className="relative h-[440px] overflow-hidden lg:h-auto lg:min-h-0 lg:flex-1">
              <Suspense fallback={<Skeleton className="absolute inset-0" />}>
                <GraphCanvas graph={graph.data} selected={selected} onSelect={select} start={start} />
              </Suspense>
            </div>
            <GraphLegend graph={graph.data} />
          </>
        )}
      </section>
      <Card size="sm" className="max-h-[420px] lg:max-h-none">
        {selected ? (
          <TopicPanel
            key={`${selected}|${linked}`}
            graph={graph.data}
            topic={selected}
            linked={linked}
            sourceId={sourceId}
            onSelect={select}
          />
        ) : (
          <TopicList graph={graph.data} onSelect={select} />
        )}
      </Card>
    </div>
  )
}

function TopicList({ graph, onSelect }: { graph: Graph; onSelect: (key: string) => void }) {
  const [query, setQuery] = useState('')
  const wanted = query.trim().toLowerCase()
  const shown = graph.nodes.filter((n) => n.name.toLowerCase().includes(wanted))

  return (
    <>
      <CardHeader>
        <CardTitle>Topics</CardTitle>
        <div className="relative">
          <Search className="absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Find a topic"
            aria-label="Find a topic"
            className="pl-8"
          />
        </div>
      </CardHeader>
      <CardContent className="min-h-0 flex-1 overflow-y-auto">
        {shown.length === 0 && <p className="text-sm text-muted-foreground">No topic matches.</p>}
        <ul>
          {shown.map((n) => (
            <li key={n.key}>
              <button
                onClick={() => onSelect(n.key)}
                className="flex w-full items-center justify-between gap-2 rounded-lg px-2 py-1.5 text-left text-sm hover:bg-neutral-100"
              >
                <span className="min-w-0 truncate">{n.name}</span>
                <span className="shrink-0 text-xs text-muted-foreground">{kindOf(n.type).label}</span>
              </button>
            </li>
          ))}
        </ul>
      </CardContent>
    </>
  )
}

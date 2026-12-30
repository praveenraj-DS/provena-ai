import { ArrowLeft, ArrowRight, Loader2, Network, RefreshCw, Search } from 'lucide-react'
import { lazy, Suspense, useMemo, useState } from 'react'

import { PageHeader } from '@/components/Shell'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { useBuildGraph, useGraph, useGraphSources, usePassages } from '@/hooks/queries'
import type { Graph, SourceGraph } from '@/lib/api'
import { shortDate } from '@/lib/format'
import { cn } from '@/lib/utils'

// The drawing library is large, so it loads only when this screen is opened.
const GraphCanvas = lazy(() => import('@/components/GraphCanvas'))

export function GraphScreen() {
  const overview = useGraphSources()
  const [sourceId, setSourceId] = useState<string | null>(null)
  const sources = overview.data?.sources ?? []
  const anyBuilt = sources.some((s) => s.built_at)

  return (
    <>
      <PageHeader
        title="Graph"
        description="The topics in your documents and how they are linked. Click one to see the text behind it."
      />
      {overview.isPending ? (
        <Skeleton className="h-64" />
      ) : overview.isError && !overview.data ? (
        <p className="text-sm text-destructive">{overview.error.message}</p>
      ) : !overview.data.configured ? (
        <Empty>
          The graph is not set up on this server. Add <code>NEO4J_URI</code>, <code>NEO4J_USERNAME</code> and{' '}
          <code>NEO4J_PASSWORD</code> to its settings.
        </Empty>
      ) : sources.length === 0 ? (
        <Empty>No documents yet. Add one under Knowledge first.</Empty>
      ) : (
        <div className="space-y-4">
          <BuildCard sources={sources} />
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
    </>
  )
}

function Empty({ children }: { children: React.ReactNode }) {
  return (
    <div className="rounded-lg border border-dashed bg-white p-8 text-center text-sm text-muted-foreground">
      {children}
    </div>
  )
}

function BuildCard({ sources }: { sources: SourceGraph[] }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Documents</CardTitle>
      </CardHeader>
      <CardContent className="divide-y">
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
    <div className="flex flex-wrap items-center justify-between gap-3 py-3 first:pt-0 last:pb-0">
      <div className="min-w-0">
        <p className="truncate text-sm font-medium">{s.doc_name}</p>
        <p className={cn('text-xs', s.status === 'failed' ? 'text-destructive' : 'text-muted-foreground')}>
          {s.status === 'building'
            ? `Reading part ${Math.min(s.done + 1, s.requests)} of ${s.requests}. You can leave this page.`
            : s.status === 'failed'
              ? `Stopped after ${s.done} of ${s.requests} parts: ${s.error}`
              : s.built_at
                ? `Graph built ${shortDate(s.built_at)}`
                : 'No graph yet'}
        </p>
      </div>
      {s.status === 'building' ? (
        <Loader2 className="size-4 animate-spin text-muted-foreground" aria-label="Building" />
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

  if (graph.isPending) return <Skeleton className="h-[560px]" />
  if (graph.isError && !graph.data) return <p className="text-sm text-destructive">{graph.error.message}</p>
  const { nodes, edges, total_nodes: total } = graph.data

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        {sources.length > 1 ? (
          <select
            aria-label="Document"
            value={sourceId ?? ''}
            onChange={(e) => onSource(e.target.value || null)}
            className="h-8 max-w-full rounded-lg border bg-white px-2 text-sm"
          >
            <option value="">All documents</option>
            {sources.map((s) => (
              <option key={s.source_id} value={s.source_id}>
                {s.doc_name}
              </option>
            ))}
          </select>
        ) : (
          <span />
        )}
        <p className="text-xs text-muted-foreground">
          {total > nodes.length ? `The ${nodes.length} best connected of ${total} topics` : `${nodes.length} topics`} ·{' '}
          {edges.length} links · bigger circles are mentioned more · scroll to zoom, drag to move
        </p>
      </div>
      {nodes.length === 0 ? (
        <Empty>No topics were found in this document.</Empty>
      ) : (
        <div className="grid gap-4 lg:grid-cols-[1fr_340px]">
          <div className="relative h-[420px] overflow-hidden rounded-xl border bg-white lg:h-[600px]">
            <Suspense fallback={<Skeleton className="absolute inset-0" />}>
              <GraphCanvas graph={graph.data} selected={selected} onSelect={setSelected} />
            </Suspense>
          </div>
          <Card className="lg:h-[600px]">
            {selected ? (
              <TopicPanel key={selected} graph={graph.data} topic={selected} sourceId={sourceId} onSelect={setSelected} />
            ) : (
              <TopicList graph={graph.data} onSelect={setSelected} />
            )}
          </Card>
        </div>
      )}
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
                <span className="shrink-0 text-xs text-muted-foreground capitalize">{n.type}</span>
              </button>
            </li>
          ))}
        </ul>
      </CardContent>
    </>
  )
}

function TopicPanel({
  graph,
  topic,
  sourceId,
  onSelect,
}: {
  graph: Graph
  topic: string
  sourceId: string | null
  onSelect: (key: string | null) => void
}) {
  // The linked topic whose shared passages are shown; null: the topic's own.
  const [other, setOther] = useState<string | null>(null)
  const passages = usePassages(topic, other, sourceId)
  const names = useMemo(() => new Map(graph.nodes.map((n) => [n.key, n.name])), [graph])
  const node = graph.nodes.find((n) => n.key === topic)
  const links = graph.edges.filter((e) => e.source === topic || e.target === topic)
  if (!node) return null

  return (
    <>
      <CardHeader>
        <Button size="xs" variant="ghost" className="-ml-2 justify-self-start" onClick={() => onSelect(null)}>
          <ArrowLeft /> All topics
        </Button>
        <CardTitle className="flex flex-wrap items-center gap-2 text-base">
          {node.name}
          <Badge variant="outline" className="capitalize">
            {node.type}
          </Badge>
        </CardTitle>
      </CardHeader>
      <CardContent className="min-h-0 flex-1 space-y-4 overflow-y-auto">
        <section>
          <h3 className="mb-1 text-xs font-medium text-muted-foreground">Links</h3>
          {links.length === 0 && <p className="text-sm text-muted-foreground">No links found.</p>}
          <ul className="space-y-0.5">
            {links.map((e) => {
              const out = e.source === topic
              const end = out ? e.target : e.source
              return (
                <li key={`${e.source}>${e.target}`} className="flex items-center gap-1">
                  <button
                    aria-pressed={other === end}
                    onClick={() => setOther(other === end ? null : end)}
                    title="Show the text that says this"
                    className={cn(
                      'min-w-0 flex-1 rounded-lg px-2 py-1.5 text-left text-sm hover:bg-neutral-100',
                      other === end && 'bg-neutral-100',
                    )}
                  >
                    {!out && <span className="font-medium">{names.get(end)} </span>}
                    <span className="text-muted-foreground">{e.labels.join(', ')}</span>
                    {out ? <span className="font-medium"> {names.get(end)}</span> : <span> this</span>}
                  </button>
                  <Button size="icon-xs" variant="ghost" aria-label={`Go to ${names.get(end)}`} onClick={() => onSelect(end)}>
                    <ArrowRight />
                  </Button>
                </li>
              )
            })}
          </ul>
        </section>
        <section>
          <h3 className="mb-1 text-xs font-medium text-muted-foreground">
            {other ? `Text linking it to ${names.get(other)}` : 'Where it is mentioned'}
          </h3>
          {passages.isPending ? (
            <Skeleton className="h-24" />
          ) : passages.isError ? (
            <p className="text-sm text-destructive">{passages.error.message}</p>
          ) : (
            <ul className="space-y-2">
              {passages.data.map((p) => (
                <li key={p.id} className="rounded-lg border bg-neutral-50 p-3">
                  <p className="mb-1 text-xs font-medium break-words">{p.label}</p>
                  <p className="text-xs break-words whitespace-pre-line text-neutral-600">
                    <Marked text={p.text} quote={p.quotes[0]} />
                  </p>
                </li>
              ))}
            </ul>
          )}
        </section>
      </CardContent>
    </>
  )
}

/** The passage, with the words that state the link highlighted. */
function Marked({ text, quote }: { text: string; quote?: string }) {
  const at = quote ? text.indexOf(quote) : -1
  if (!quote || at < 0) return text
  return (
    <>
      {text.slice(0, at)}
      <mark className="rounded-sm bg-amber-100 text-foreground">{quote}</mark>
      {text.slice(at + quote.length)}
    </>
  )
}

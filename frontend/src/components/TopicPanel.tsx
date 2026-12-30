import { ArrowLeft, ArrowRight } from 'lucide-react'
import { useMemo, useState } from 'react'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { usePassages } from '@/hooks/queries'
import type { Graph } from '@/lib/api'
import { cn } from '@/lib/utils'

/** One topic: its links, and the text that mentions it. Goes inside a Card. */
export function TopicPanel({
  graph,
  topic,
  linked = null,
  sourceId,
  onSelect,
}: {
  graph: Graph
  topic: string
  /** Open on what links it to this other topic. */
  linked?: string | null
  sourceId: string | null
  onSelect: (key: string | null) => void
}) {
  // The linked topic whose shared passages are shown; null: the topic's own.
  const [other, setOther] = useState<string | null>(linked)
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
        <CardTitle className="flex flex-wrap items-center gap-2">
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

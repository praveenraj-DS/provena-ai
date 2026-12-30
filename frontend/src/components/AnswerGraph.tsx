import { X } from 'lucide-react'
import { lazy, Suspense, useState } from 'react'

import { GraphLegend } from '@/components/GraphLegend'
import { TopicPanel } from '@/components/TopicPanel'
import { Card } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { useAnswerGraph } from '@/hooks/queries'
import type { ChatResponse } from '@/lib/api'
import { cn } from '@/lib/utils'

const GraphCanvas = lazy(() => import('@/components/GraphCanvas'))

export function passagesOf(reply: ChatResponse): string[] {
  return [...new Set(reply.citations.flatMap((c) => c.passage ?? []))]
}

/** Beside the chat: the topics in the passages an answer came from, and how they are linked. */
export function AnswerGraph({ reply, question, onClose }: { reply: ChatResponse; question: string; onClose: () => void }) {
  const graph = useAnswerGraph(passagesOf(reply), reply.answer)
  const [selected, setSelected] = useState<string | null>(null)
  const [linked, setLinked] = useState<string | null>(null)
  const select = (key: string | null, other?: string) => {
    setSelected(key)
    setLinked(other ?? null)
  }
  const nodes = graph.data?.nodes ?? []

  return (
    <aside
      aria-label="Topics behind the answer"
      className="fixed inset-y-0 right-0 z-40 flex w-full max-w-md xl:max-w-3xl flex-col border-l bg-white shadow-xl xl:static xl:z-auto xl:w-[46%] xl:shrink-0 xl:shadow-none animate-in fade-in slide-in-from-right-8 duration-200"
    >
      <header className="flex items-start gap-2 border-b px-4 py-2.5">
        <div className="min-w-0 flex-1">
          <h2 className="text-sm font-semibold">Topics behind the answer</h2>
          <p className="truncate text-xs text-muted-foreground" title={question}>
            {question}
          </p>
        </div>
        <button onClick={onClose} aria-label="Close topics" className="rounded-md p-1.5 text-neutral-500 hover:bg-neutral-100">
          <X className="size-4" />
        </button>
      </header>
      {graph.isPending ? (
        <Skeleton className="m-4 flex-1" />
      ) : graph.isError ? (
        <p className="p-4 text-sm text-destructive">{graph.error.message}</p>
      ) : nodes.length === 0 ? (
        <p className="p-6 text-center text-sm text-muted-foreground">
          No topics to show for this answer. If its document has no graph yet, build one on the{' '}
          <a href="#/graph" className="font-medium text-foreground underline">
            Graph
          </a>{' '}
          screen.
        </p>
      ) : (
        <>
          <div className="relative min-h-48 flex-1 overflow-hidden">
            <Suspense fallback={<Skeleton className="absolute inset-0" />}>
              <GraphCanvas graph={graph.data} selected={selected} onSelect={select} start={10} />
            </Suspense>
          </div>
          <GraphLegend graph={graph.data} />
          {selected ? (
            <Card size="sm" className="h-2/5 shrink-0 rounded-none border-t ring-0">
              <TopicPanel key={`${selected}|${linked}`} graph={graph.data} topic={selected} linked={linked} sourceId={null} onSelect={select} />
            </Card>
          ) : (
            <div className="max-h-36 shrink-0 space-y-3 overflow-y-auto border-t p-4">
              <p className="text-xs text-muted-foreground">
                {/* Without both kinds, all circles look the same. */}
                {nodes.some((n) => n.named) && nodes.some((n) => !n.named) && 'Dark circles are named in the answer. '}
                Click a circle or a relationship to see the text behind it.
              </p>
              <ul className="flex flex-wrap gap-1.5">
                {nodes.map((n) => (
                  <li key={n.key}>
                    <button
                      onClick={() => select(n.key)}
                      className={cn(
                        'rounded-full border px-2.5 py-1 text-xs hover:border-neutral-400',
                        n.named ? 'border-neutral-400 font-medium' : 'text-neutral-600',
                      )}
                    >
                      {n.name}
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </>
      )}
    </aside>
  )
}

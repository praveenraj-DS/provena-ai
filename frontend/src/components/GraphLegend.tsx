import type { Graph } from '@/lib/api'
import { EDGE, kindOf, KINDS, NODE, NODE_LIGHT } from '@/lib/graphView'

const DASH = { none: undefined, line: undefined, double: undefined, dashed: '3 2', dotted: '0.1 2.6' }

/** What the circles and lines mean: only the kinds that are in this graph. */
export function GraphLegend({ graph }: { graph: Graph }) {
  const kinds = Object.keys(KINDS).filter((k) => graph.nodes.some((n) => n.type === k))
  const named = graph.nodes.some((n) => n.named) // then dark and light mean something else
  return (
    <ul className="flex shrink-0 flex-wrap items-center justify-center gap-x-6 gap-y-1.5 border-t bg-white px-4 py-2.5 text-xs font-medium">
      {kinds.map((k) => {
        const { label, ring, light } = kindOf(k)
        const color = light && !named ? NODE_LIGHT : NODE
        return (
          <li key={k} className="flex items-center gap-2">
            <svg viewBox="0 0 20 20" className="size-5" aria-hidden>
              <circle cx="10" cy="10" r="5" fill={color} />
              {ring !== 'none' && (
                <circle
                  cx="10" cy="10" r="7.2" fill="none" stroke={color}
                  strokeWidth={ring === 'dotted' ? 1.6 : 1} strokeDasharray={DASH[ring]} strokeLinecap={ring === 'dotted' ? 'round' : 'butt'}
                />
              )}
              {ring === 'double' && <circle cx="10" cy="10" r="9.2" fill="none" stroke={color} />}
            </svg>
            {label}
          </li>
        )
      })}
      <li className="flex items-center gap-2">
        <span aria-hidden className="h-2.5 w-5 rounded-[3px] border" style={{ borderColor: EDGE }} />
        Relationship
      </li>
    </ul>
  )
}

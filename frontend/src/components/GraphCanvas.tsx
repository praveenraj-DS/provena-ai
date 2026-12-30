import { useEffect, useMemo, useRef, useState } from 'react'
import ForceGraph2D, { type ForceGraphMethods } from 'react-force-graph-2d'

import type { Graph } from '@/lib/api'

interface CanvasNode {
  id: string
  name: string
  radius: number
  named: boolean
  x?: number
  y?: number
}

interface CanvasLink {
  source: string | CanvasNode
  target: string | CanvasNode
  label: string
}

const INK = '#171717'
const NODE = '#737373'
const FADED = '#d4d4d4'
const SELECTED = '#2a78d6'
const EDGE = '#d4d4d4'
const SURFACE = '#ffffff'
const ALWAYS_LABELLED = 12 // the best connected; others show their name when zoomed in

const idOf = (end: string | CanvasNode) => (typeof end === 'string' ? end : end.id)

/** The drawing. Everything in it can also be reached from the list beside it. */
export default function GraphCanvas({
  graph,
  selected,
  onSelect,
}: {
  graph: Graph
  selected: string | null
  onSelect: (key: string | null) => void
}) {
  const box = useRef<HTMLDivElement>(null)
  const force = useRef<ForceGraphMethods<CanvasNode, CanvasLink>>(undefined)
  const fitted = useRef(false)
  const [size, setSize] = useState({ width: 0, height: 0 })

  useEffect(() => {
    const el = box.current
    if (!el) return
    const observer = new ResizeObserver(() => setSize({ width: el.clientWidth, height: el.clientHeight }))
    observer.observe(el)
    return () => observer.disconnect()
  }, [])

  // The drawing library writes positions into these objects, so they are copies.
  const data = useMemo(
    () => ({
      nodes: graph.nodes.map(
        (n): CanvasNode => ({ id: n.key, name: n.name, named: n.named, radius: 4 + Math.min(8, Math.sqrt(n.mentions) * 1.6) }),
      ),
      links: graph.edges.map((e): CanvasLink => ({ source: e.source, target: e.target, label: e.labels.join(', ') })),
    }),
    [graph],
  )

  const labelled = useMemo(() => new Set(graph.nodes.slice(0, ALWAYS_LABELLED).map((n) => n.key)), [graph])

  const near = useMemo(() => {
    const keys = new Set<string>()
    if (!selected) return keys
    keys.add(selected)
    for (const e of graph.edges) {
      if (e.source === selected) keys.add(e.target)
      if (e.target === selected) keys.add(e.source)
    }
    return keys
  }, [graph, selected])

  useEffect(() => {
    fitted.current = false // fit the new drawing once it settles
    force.current?.d3Force('charge')?.strength(-140)
    force.current?.d3Force('link')?.distance(60)
    // A gentle pull to the middle, or unlinked groups drift out of view.
    force.current?.d3Force('middle', (alpha: number) => {
      for (const n of data.nodes as (CanvasNode & { vx: number; vy: number })[]) {
        n.vx -= (n.x ?? 0) * 0.08 * alpha
        n.vy -= (n.y ?? 0) * 0.08 * alpha
      }
    })
    force.current?.d3ReheatSimulation()
  }, [data, size.width])

  useEffect(() => {
    const node = data.nodes.find((n) => n.id === selected)
    if (node?.x === undefined || node.y === undefined) return
    force.current?.centerAt(node.x, node.y, 400)
    // Close enough for the names around it not to overlap.
    if ((force.current?.zoom() ?? 0) < 2.2) force.current?.zoom(2.2, 400)
  }, [selected, data])

  const touches = (l: CanvasLink) => selected !== null && (idOf(l.source) === selected || idOf(l.target) === selected)

  return (
    <div
      ref={box}
      role="img"
      aria-label={`Graph of ${graph.nodes.length} topics and ${graph.edges.length} links. The list next to it has the same content.`}
      className="absolute inset-0"
    >
      {size.width > 0 && (
        <ForceGraph2D<CanvasNode, CanvasLink>
          ref={force}
          width={size.width}
          height={size.height}
          graphData={data}
          backgroundColor={SURFACE}
          cooldownTicks={120}
          maxZoom={6} // or one or two topics would fill the whole box
          onEngineStop={() => {
            if (!fitted.current) force.current?.zoomToFit(400, 40)
            fitted.current = true
          }}
          onNodeClick={(n) => onSelect(n.id)}
          onBackgroundClick={() => onSelect(null)}
          // Names come from documents: shown as text, never as HTML.
          nodeLabel={(n) => asText(n.name)}
          linkLabel={(l) => asText(l.label)}
          linkColor={(l) => (touches(l) ? SELECTED : EDGE)}
          linkWidth={(l) => (touches(l) ? 2 : 1)}
          linkHoverPrecision={6}
          linkDirectionalArrowLength={4}
          linkDirectionalArrowRelPos={0.9}
          nodePointerAreaPaint={(n, color, ctx) => {
            ctx.fillStyle = color
            ctx.beginPath()
            ctx.arc(n.x ?? 0, n.y ?? 0, n.radius + 4, 0, 2 * Math.PI)
            ctx.fill()
          }}
          nodeCanvasObject={(n, ctx, scale) => {
            const x = n.x ?? 0
            const y = n.y ?? 0
            const faded = selected !== null && !near.has(n.id)
            ctx.beginPath()
            ctx.arc(x, y, n.radius, 0, 2 * Math.PI)
            ctx.fillStyle = n.id === selected ? SELECTED : faded ? FADED : n.named ? INK : NODE
            ctx.fill()
            ctx.lineWidth = 2 / scale
            ctx.strokeStyle = SURFACE
            ctx.stroke()

            if (selected !== null ? faded : !labelled.has(n.id) && scale < 1.8) return
            const name = n.name.length > 28 ? `${n.name.slice(0, 27)}…` : n.name
            ctx.font = `${n.id === selected ? 600 : 400} ${12 / scale}px "Geist Variable", sans-serif`
            ctx.textAlign = 'center'
            ctx.textBaseline = 'top'
            ctx.lineWidth = 3 / scale
            ctx.strokeStyle = SURFACE
            ctx.strokeText(name, x, y + n.radius + 2 / scale)
            ctx.fillStyle = INK
            ctx.fillText(name, x, y + n.radius + 2 / scale)
          }}
        />
      )}
    </div>
  )
}

function asText(value: string) {
  const el = document.createElement('span')
  el.textContent = value
  return el.outerHTML
}

import { Camera, Maximize, Minus, Plus } from 'lucide-react'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import ForceGraph2D, { type ForceGraphMethods } from 'react-force-graph-2d'

import type { Graph } from '@/lib/api'
import {
  EDGE, EDGE_ON, firstTopics, kindOf, neighbours, NODE, NODE_LIGHT, openTopic, pairs, type Pair, type Ring,
} from '@/lib/graphView'

interface CanvasNode {
  id: string
  name: string
  type: string
  radius: number
  light: boolean
  /** Linked topics that are not drawn yet. */
  more: number
  x?: number
  y?: number
  vx?: number
  vy?: number
}

interface CanvasLink {
  id: string
  source: string | CanvasNode
  target: string | CanvasNode
  labels: Pair['labels']
  /** Where on the line its label sits, 0 to 1. */
  at: number
}

const SURFACE = '#f8fafb'
const DOT = '#d9e0e4'
const FONT = '"Geist Variable", sans-serif'
const PILL = 10 // text size of a relationship, in graph units
const PILL_HEIGHT = 18
const BADGE = 7 // the "+" on a topic
// Kept free around the drawing: the buttons are on the right, the count is below.
const ROOM = { left: 24, right: 68, top: 24, bottom: 52 }
const MIN_ZOOM = 0.15
const MAX_ZOOM = 3

const idOf = (end: string | CanvasNode) => (typeof end === 'string' ? end : end.id)
const cut = (text: string, max: number) => (text.length > max ? `${text.slice(0, max - 1)}…` : text)
const calm = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches

/** The drawing. Everything in it can also be reached from the list beside it. */
export default function GraphCanvas({
  graph,
  selected,
  onSelect,
  start = 12,
}: {
  graph: Graph
  selected: string | null
  /** `other`: a relationship was clicked, this is its other end. */
  onSelect: (key: string | null, other?: string) => void
  /** How many topics to show at first; the rest open with "+". */
  start?: number
}) {
  const box = useRef<HTMLDivElement>(null)
  const force = useRef<ForceGraphMethods<CanvasNode, CanvasLink>>(undefined)
  const follow = useRef(true) // keep everything in view until they move it themselves
  const own = useRef<string | null>(null) // chosen in the drawing: the view stays where it is
  const [size, setSize] = useState({ width: 0, height: 0 })
  const [zoom, setZoom] = useState(1)
  const [hovered, setHovered] = useState<string | null>(null) // a topic or a line
  const [fanned, setFanned] = useState<string | null>(null) // the line whose relationships are all shown

  const near = useMemo(() => neighbours(graph), [graph])
  const [shown, setShown] = useState(() => firstTopics(graph, near, start))
  const [last, setLast] = useState(selected)
  if (last !== selected) {
    // Chosen from the list: it may not be drawn yet.
    setLast(selected)
    if (selected && !shown.has(selected)) setShown(openTopic(shown, near, selected))
  }

  useEffect(() => {
    const el = box.current
    if (!el) return
    const observer = new ResizeObserver(() => setSize({ width: el.clientWidth, height: el.clientHeight }))
    observer.observe(el)
    return () => observer.disconnect()
  }, [])

  // The drawing library writes positions into these objects. They are kept, so
  // topics stay where they are when others are added.
  const [placed] = useState(() => new Map<string, CanvasNode>())
  const names = useRef<Box[]>([]) // the names drawn in this frame
  const data = useMemo(() => {
    const anyNamed = graph.nodes.some((n) => n.named)
    const nodes = graph.nodes
      .filter((n) => shown.has(n.key))
      .map((n) => {
        const linked = near.get(n.key) ?? []
        const beside = linked.map((k) => placed.get(k)).find((p) => p?.x !== undefined)
        const angle = placed.size * 2.4 // spread new ones around the topic they belong to
        const node: CanvasNode = placed.get(n.key) ?? {
          id: n.key,
          name: n.name,
          type: n.type,
          radius: 27 + Math.min(9, Math.sqrt(n.mentions) * 1.8),
          light: anyNamed ? !n.named : Boolean(kindOf(n.type).light),
          more: 0,
          ...(beside && { x: (beside.x ?? 0) + 60 * Math.cos(angle), y: (beside.y ?? 0) + 60 * Math.sin(angle) }),
        }
        placed.set(n.key, node)
        return node
      })
    for (const n of nodes) n.more = (near.get(n.id) ?? []).filter((k) => !shown.has(k)).length
    return { nodes, links: pairs(graph, shown).map((p): CanvasLink => ({ ...p, at: 0.5 })) }
  }, [graph, shown, near, placed])

  /** Everything, or only `keys`, in view and not larger than life. */
  const fit = useCallback(
    (ms: number, keys?: Set<string>) => {
      const nodes = data.nodes.filter((n) => n.x !== undefined && (!keys || keys.has(n.id)))
      if (!force.current || nodes.length === 0 || size.width === 0) return
      const left = Math.min(...nodes.map((n) => (n.x ?? 0) - n.radius))
      const right = Math.max(...nodes.map((n) => (n.x ?? 0) + n.radius))
      const top = Math.min(...nodes.map((n) => (n.y ?? 0) - n.radius))
      const bottom = Math.max(...nodes.map((n) => (n.y ?? 0) + n.radius))
      const k = Math.min(
        1.25,
        Math.max(MIN_ZOOM, Math.min((size.width - ROOM.left - ROOM.right) / (right - left), (size.height - ROOM.top - ROOM.bottom) / (bottom - top))),
      )
      force.current.centerAt(
        (left + right + (ROOM.right - ROOM.left) / k) / 2,
        (top + bottom + (ROOM.bottom - ROOM.top) / k) / 2,
        ms,
      )
      force.current.zoom(k, ms)
    },
    [data, size],
  )

  useEffect(() => {
    const graphics = force.current
    if (!graphics || size.width === 0) return
    follow.current = true
    graphics.d3Force('charge')?.strength(-1500).distanceMax(900)
    graphics.d3Force('link')?.distance((l: CanvasLink) => {
      const most = Math.max(...[l.source, l.target].map((e) => (near.get(idOf(e)) ?? []).filter((k) => shown.has(k)).length))
      return 135 + 5 * Math.min(most, 16)
    })
    // A gentle pull to the middle, stronger along the short side: fills the box.
    const wide = Math.min(2.2, Math.max(0.5, size.width / Math.max(size.height, 1)))
    graphics.d3Force('middle', (alpha: number) => {
      for (const n of data.nodes) {
        n.vx = (n.vx ?? 0) - (n.x ?? 0) * 0.07 * alpha
        n.vy = (n.vy ?? 0) - (n.y ?? 0) * 0.07 * wide * wide * alpha
      }
    })
    graphics.d3Force('apart', () => {
      data.nodes.forEach((a, i) => {
        for (const b of data.nodes.slice(i + 1)) {
          const dx = (b.x ?? 0) - (a.x ?? 0) || 0.1
          const dy = (b.y ?? 0) - (a.y ?? 0) || 0.1
          const far = Math.hypot(dx, dy)
          const push = (a.radius + b.radius + 34 - far) / far / 4
          if (push <= 0) continue
          a.vx = (a.vx ?? 0) - dx * push
          a.vy = (a.vy ?? 0) - dy * push
          b.vx = (b.vx ?? 0) + dx * push
          b.vy = (b.vy ?? 0) + dy * push
        }
      })
    })
    // Off the lines between others, or a topic covers their relationship.
    // Only once they are nearly settled: earlier it would trap them on the wrong side.
    graphics.d3Force('clear', (alpha: number) => {
      if (alpha > 0.2) return
      for (const l of data.links) {
        const [a, b] = [l.source, l.target] as CanvasNode[]
        const [ax, ay] = [a.x ?? 0, a.y ?? 0]
        const [lx, ly] = [(b.x ?? 0) - ax, (b.y ?? 0) - ay]
        const long = lx * lx + ly * ly || 1
        for (const n of data.nodes) {
          if (n === a || n === b) continue
          const t = (((n.x ?? 0) - ax) * lx + ((n.y ?? 0) - ay) * ly) / long
          if (t < 0.05 || t > 0.95) continue
          const dx = (n.x ?? 0) - ax - t * lx
          const dy = (n.y ?? 0) - ay - t * ly
          const far = Math.hypot(dx, dy) || 0.1
          const push = (n.radius + 16 - far) / far / 5
          if (push <= 0) continue
          n.vx = (n.vx ?? 0) + dx * push
          n.vy = (n.vy ?? 0) + dy * push
        }
      }
    })
    graphics.d3ReheatSimulation()
  }, [data, near, shown, size])

  const around = useMemo(() => new Set(selected ? [selected, ...(near.get(selected) ?? [])] : []), [near, selected])

  useEffect(() => {
    if (!selected) own.current = null
    else if (own.current !== selected) fit(calm() ? 0 : 400, around)
    // Only when another topic is chosen, not on every new layout.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selected])

  function choose(key: string | null, other?: string) {
    own.current = key
    onSelect(key, other)
  }

  function clickNode(n: CanvasNode, e: MouseEvent) {
    const at = force.current?.screen2GraphCoords(e.offsetX, e.offsetY)
    const b = badgeOf(n)
    if (n.more > 0 && at && Math.hypot(at.x - b.x, at.y - b.y) < BADGE + 4) setShown(openTopic(shown, near, n.id))
    else choose(n.id)
  }

  function clickLink(l: CanvasLink) {
    setFanned(l.labels.length > 1 && fanned !== l.id ? l.id : null)
    choose(idOf(l.source), idOf(l.target))
  }

  function zoomTo(k: number) {
    follow.current = false
    force.current?.zoom(Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, k)), calm() ? 0 : 200)
  }

  function save() {
    box.current?.querySelector('canvas')?.toBlob((blob) => {
      if (!blob) return
      const link = document.createElement('a')
      link.href = URL.createObjectURL(blob)
      link.download = 'graph.png'
      link.click()
      setTimeout(() => URL.revokeObjectURL(link.href), 1000)
    })
  }

  const active = (l: CanvasLink) =>
    l.id === hovered || l.id === fanned || [idOf(l.source), idOf(l.target)].some((k) => k === selected || k === hovered)
  const hidden = graph.nodes.length - shown.size

  return (
    <div className="absolute inset-0" style={{ backgroundColor: SURFACE }}>
      <div
        ref={box}
        role="img"
        aria-label={`Graph of ${graph.nodes.length} topics and ${graph.edges.length} links. The list next to it has the same content.`}
        className="absolute inset-0"
        onPointerDown={() => (follow.current = false)}
        onWheel={() => (follow.current = false)}
      >
        {size.width > 0 && (
          <ForceGraph2D<CanvasNode, CanvasLink>
            ref={force}
            width={size.width}
            height={size.height}
            graphData={data}
            backgroundColor={SURFACE}
            warmupTicks={calm() ? 150 : 20}
            cooldownTicks={calm() ? 0 : 130}
            minZoom={MIN_ZOOM}
            maxZoom={MAX_ZOOM}
            onZoom={({ k }) => setZoom(k)}
            onEngineTick={() => follow.current && fit(0)}
            onEngineStop={() => {
              placeLabels(data.nodes, data.links)
              if (follow.current) fit(0)
              follow.current = false
            }}
            onNodeDragEnd={() => placeLabels(data.nodes, data.links)}
            onNodeClick={clickNode}
            onLinkClick={clickLink}
            onNodeHover={(n) => setHovered(n?.id ?? null)}
            onLinkHover={(l) => setHovered(l?.id ?? null)}
            onBackgroundClick={() => {
              setFanned(null)
              choose(null)
            }}
            // Names come from documents: shown as text, never as HTML.
            nodeLabel={(n) => asText(n.more ? `${n.name} · + shows ${n.more} more` : n.name)}
            linkLabel={(l) => asText(l.labels.map((x) => x.text).join(', '))}
            onRenderFramePre={(ctx, scale) => {
              names.current = []
              dots(ctx, scale)
            }}
            linkCanvasObject={(l, ctx, scale) => {
              const on = active(l)
              ctx.globalAlpha = selected !== null && !on ? 0.3 : 1
              drawLink(l, ctx, scale, on, l.id === fanned)
              ctx.globalAlpha = 1
            }}
            linkPointerAreaPaint={(l, color, ctx, scale) => {
              const [a, b] = [l.source, l.target] as CanvasNode[]
              ctx.strokeStyle = ctx.fillStyle = color
              ctx.lineWidth = 8 / scale
              ctx.beginPath()
              ctx.moveTo(a.x ?? 0, a.y ?? 0)
              ctx.lineTo(b.x ?? 0, b.y ?? 0)
              ctx.stroke()
              for (const p of pillsOf(l, l.id === fanned)) {
                ctx.fillRect(p.x - p.width / 2, p.y - PILL_HEIGHT / 2, p.width, PILL_HEIGHT + (p.extra ? 14 : 0))
              }
            }}
            nodePointerAreaPaint={(n, color, ctx) => {
              const b = badgeOf(n)
              ctx.fillStyle = color
              disc(ctx, n.x ?? 0, n.y ?? 0, n.radius + 4)
              ctx.fill()
              if (n.more === 0) return
              disc(ctx, b.x, b.y, BADGE + 3)
              ctx.fill()
            }}
            nodeCanvasObject={(n, ctx, scale) => {
              ctx.globalAlpha = selected !== null && !around.has(n.id) ? 0.3 : 1
              drawNode(n, ctx, scale, n.id === selected, n.id === hovered, names.current)
              ctx.globalAlpha = 1
            }}
          />
        )}
      </div>

      <div className="absolute top-3 right-3 flex flex-col items-center gap-2">
        <Tool label="Show everything" onClick={() => fit(calm() ? 0 : 400)}>
          <Maximize />
        </Tool>
        <Tool label="Save as a picture" onClick={save}>
          <Camera />
        </Tool>
        <div className="flex flex-col items-center rounded-lg border bg-white shadow-sm">
          <Tool bare label="Zoom in" onClick={() => zoomTo(zoom * 1.3)}>
            <Plus />
          </Tool>
          <input
            type="range"
            aria-label="Zoom"
            min={Math.log(MIN_ZOOM)}
            max={Math.log(MAX_ZOOM)}
            step={0.01}
            value={Math.log(zoom)}
            onChange={(e) => {
              follow.current = false
              force.current?.zoom(Math.exp(Number(e.target.value)))
            }}
            className="hidden h-24 w-4 cursor-pointer accent-neutral-800 [direction:rtl] [writing-mode:vertical-lr] sm:block"
          />
          <Tool bare label="Zoom out" onClick={() => zoomTo(zoom / 1.3)}>
            <Minus />
          </Tool>
        </div>
      </div>

      {(hidden > 0 || shown.size > start) && (
        <div className="absolute bottom-3 left-3 flex items-center gap-2 rounded-lg border bg-white px-2.5 py-1.5 text-xs shadow-sm">
          <span className="text-muted-foreground">
            {shown.size} of {graph.nodes.length} topics
          </span>
          {hidden > 0 && (
            <button className="font-medium hover:underline" onClick={() => setShown(new Set(graph.nodes.map((n) => n.key)))}>
              Show all
            </button>
          )}
          {shown.size > start && (
            <button
              className="font-medium hover:underline"
              onClick={() => {
                choose(null)
                setShown(firstTopics(graph, near, start))
              }}
            >
              Show fewer
            </button>
          )}
        </div>
      )}
    </div>
  )
}

function Tool({ label, bare, onClick, children }: { label: string; bare?: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      type="button"
      title={label}
      aria-label={label}
      onClick={onClick}
      className={`flex size-8 items-center justify-center rounded-lg text-neutral-700 hover:bg-neutral-100 [&_svg]:size-4 ${bare ? '' : 'border bg-white shadow-sm'}`}
    >
      {children}
    </button>
  )
}

function asText(value: string) {
  const el = document.createElement('span')
  el.textContent = value
  return el.outerHTML
}

// ---------- drawing ----------

function disc(ctx: CanvasRenderingContext2D, x: number, y: number, r: number) {
  ctx.beginPath()
  ctx.arc(x, y, r, 0, 2 * Math.PI)
}

/** The dotted paper, which moves and grows with the drawing. */
function dots(ctx: CanvasRenderingContext2D, scale: number) {
  const step = scale < 0.35 ? 96 : scale < 0.7 ? 48 : 24
  const inverse = ctx.getTransform().inverse()
  const from = inverse.transformPoint({ x: 0, y: 0 })
  const to = inverse.transformPoint({ x: ctx.canvas.width, y: ctx.canvas.height })
  const size = 1.4 / scale
  ctx.fillStyle = DOT
  for (let x = Math.floor(from.x / step) * step; x < to.x; x += step) {
    for (let y = Math.floor(from.y / step) * step; y < to.y; y += step) ctx.fillRect(x, y, size, size)
  }
}

const badgeOf = (n: CanvasNode) => ({ x: (n.x ?? 0) + n.radius * 0.72, y: (n.y ?? 0) - n.radius * 0.72 })

const RINGS: Record<Ring, number[]> = { none: [], line: [], double: [], dashed: [5, 3], dotted: [0.1, 3.5] }

interface Box {
  x: number
  y: number
  width: number
}

function drawNode(n: CanvasNode, ctx: CanvasRenderingContext2D, scale: number, selected: boolean, hovered: boolean, names: Box[]) {
  const x = n.x ?? 0
  const y = n.y ?? 0
  const color = n.light ? NODE_LIGHT : NODE
  // Paper behind it, so that lines end at the ring.
  disc(ctx, x, y, n.radius + 5)
  ctx.fillStyle = SURFACE
  ctx.fill()
  disc(ctx, x, y, n.radius)
  ctx.fillStyle = color
  ctx.fill()

  const { ring } = kindOf(n.type)
  if (selected || hovered) {
    disc(ctx, x, y, n.radius + 3.5)
    ctx.strokeStyle = EDGE_ON
    ctx.lineWidth = selected ? 3 : 1.5
    ctx.stroke()
  } else if (ring !== 'none') {
    ctx.strokeStyle = color
    ctx.lineWidth = ring === 'dotted' ? 2 : 1.2
    ctx.lineCap = ring === 'dotted' ? 'round' : 'butt'
    ctx.setLineDash(RINGS[ring])
    disc(ctx, x, y, n.radius + 3)
    ctx.stroke()
    ctx.setLineDash([])
    ctx.lineCap = 'butt'
    if (ring === 'double') {
      disc(ctx, x, y, n.radius + 5.5)
      ctx.stroke()
    }
  }

  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  if (scale < 0.6) {
    // Too small to read inside: the name goes below, always the same size, where
    // it covers no other. The best connected come first.
    const name = cut(n.name, 18)
    ctx.font = `500 ${11 / scale}px ${FONT}`
    const top = y + n.radius + 12 / scale
    const width = ctx.measureText(name).width
    const covers = names.some((o) => Math.abs(o.x - x) < (o.width + width) / 2 + 4 / scale && Math.abs(o.y - top) < 14 / scale)
    if (covers && !selected && !hovered) return
    names.push({ x, y: top, width })
    ctx.lineWidth = 3 / scale
    ctx.strokeStyle = SURFACE
    ctx.strokeText(name, x, top)
    ctx.fillStyle = NODE
    ctx.fillText(name, x, top)
  } else {
    const { lines, size } = wrapped(ctx, n)
    ctx.font = `500 ${size}px ${FONT}`
    ctx.fillStyle = '#ffffff'
    lines.forEach((line, i) => ctx.fillText(line, x, y + (i - (lines.length - 1) / 2) * size * 1.25))
  }

  if (n.more > 0) {
    const b = badgeOf(n)
    disc(ctx, b.x, b.y, BADGE)
    ctx.fillStyle = '#ffffff'
    ctx.fill()
    ctx.strokeStyle = EDGE
    ctx.lineWidth = 1
    ctx.stroke()
    ctx.strokeStyle = NODE
    ctx.lineWidth = 1.3
    ctx.beginPath()
    ctx.moveTo(b.x - 3, b.y)
    ctx.lineTo(b.x + 3, b.y)
    ctx.moveTo(b.x, b.y - 3)
    ctx.lineTo(b.x, b.y + 3)
    ctx.stroke()
  }
}

/** The name in up to three lines that fit in the circle. */
function wrapped(ctx: CanvasRenderingContext2D, n: CanvasNode): { lines: string[]; size: number } {
  const width = n.radius * 1.7
  const words = n.name.split(/\s+/)
  for (const size of [10, 9, 8, 7]) {
    ctx.font = `500 ${size}px ${FONT}`
    const lines: string[] = []
    for (const word of words) {
      const longer = lines.length ? `${lines.at(-1)} ${word}` : word
      if (lines.length && ctx.measureText(longer).width <= width) lines[lines.length - 1] = longer
      else lines.push(word)
    }
    if (lines.length <= 3 && lines.every((l) => ctx.measureText(l).width <= width)) return { lines, size }
    if (size > 7) continue
    const short = lines.slice(0, 3)
    if (lines.length > 3) short[2] += '…'
    return {
      size,
      lines: short.map((line) => {
        let text = line
        while (text.length > 2 && ctx.measureText(text).width > width) text = `${text.slice(0, -2).trimEnd()}…`
        return text
      }),
    }
  }
  return { lines: [n.name], size: 7 }
}

interface Pill {
  text: string
  back: boolean
  x: number
  y: number
  width: number
  /** What the small circle under it says. */
  extra?: string
}

const ruler = document.createElement('canvas').getContext('2d')
const widths = new Map<string, number>()
function widthOf(text: string) {
  let width = widths.get(text)
  if (width === undefined) {
    if (ruler) ruler.font = `400 ${PILL}px ${FONT}`
    width = (ruler?.measureText(text).width ?? text.length * 5) + 14
    widths.set(text, width)
  }
  return width
}

/** Its relationships: the first with "+2" under it, or all of them on top of each other. */
function pillsOf(l: CanvasLink, fanned: boolean, at = l.at): Pill[] {
  const [a, b] = [l.source, l.target] as CanvasNode[]
  const x = (a.x ?? 0) + ((b.x ?? 0) - (a.x ?? 0)) * at
  const y = (a.y ?? 0) + ((b.y ?? 0) - (a.y ?? 0)) * at
  const pill = (label: Pair['labels'][number], dy: number, extra?: string): Pill => {
    const text = cut(label.text, 26)
    return { text, back: label.back, x, y: y + dy, width: widthOf(text), extra }
  }
  const { labels } = l
  if (labels.length === 0) return []
  if (!fanned) return [pill(labels[0], 0, labels.length > 1 ? `+${labels.length - 1}` : undefined)]
  return labels.map((label, i) =>
    pill(label, (i - (labels.length - 1) / 2) * (PILL_HEIGHT + 2), i === labels.length - 1 ? '–' : undefined),
  )
}

function drawLink(l: CanvasLink, ctx: CanvasRenderingContext2D, scale: number, on: boolean, fanned: boolean) {
  const [a, b] = [l.source, l.target] as CanvasNode[]
  if (a.x === undefined || a.y === undefined || b.x === undefined || b.y === undefined) return
  const pills = pillsOf(l, fanned)
  ctx.strokeStyle = on ? EDGE_ON : EDGE
  ctx.lineWidth = (on ? 1.6 : 1) / Math.min(scale, 1)
  ctx.beginPath()
  for (const p of fanned ? pills : [null]) {
    ctx.moveTo(a.x, a.y)
    if (p) ctx.lineTo(p.x, p.y)
    ctx.lineTo(b.x, b.y)
  }
  ctx.stroke()

  if (!fanned && l.labels.length > 0) {
    // Which way it reads; both ways gets no arrow.
    if (l.labels.every((x) => !x.back)) arrow(ctx, a, b)
    else if (l.labels.every((x) => x.back)) arrow(ctx, b, a)
  }

  if (scale < 0.6 && !on) return // too small to read
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  for (const p of pills) {
    if (p.extra) {
      disc(ctx, p.x, p.y + PILL_HEIGHT / 2 + 8, 7)
      ctx.fillStyle = '#ffffff'
      ctx.fill()
      ctx.lineWidth = 0.8
      ctx.stroke()
      ctx.font = `400 7px ${FONT}`
      ctx.fillStyle = '#4a575e'
      ctx.fillText(p.extra, p.x, p.y + PILL_HEIGHT / 2 + 8.4)
    }
    ctx.beginPath()
    ctx.roundRect(p.x - p.width / 2, p.y - PILL_HEIGHT / 2, p.width, PILL_HEIGHT, 5)
    ctx.fillStyle = '#ffffff'
    ctx.fill()
    ctx.lineWidth = on ? 1.2 : 0.8
    ctx.stroke()
    ctx.font = `400 ${PILL}px ${FONT}`
    ctx.fillStyle = on ? NODE : '#4a575e'
    ctx.fillText(p.text, p.x, p.y + 0.5)
  }
}

function arrow(ctx: CanvasRenderingContext2D, from: CanvasNode, to: CanvasNode) {
  const dx = (to.x ?? 0) - (from.x ?? 0)
  const dy = (to.y ?? 0) - (from.y ?? 0)
  const far = Math.hypot(dx, dy) || 1
  const [ux, uy] = [dx / far, dy / far]
  const x = (to.x ?? 0) - ux * (to.radius + 6)
  const y = (to.y ?? 0) - uy * (to.radius + 6)
  ctx.beginPath()
  ctx.moveTo(x, y)
  ctx.lineTo(x - ux * 6 - uy * 3, y - uy * 6 + ux * 3)
  ctx.lineTo(x - ux * 6 + uy * 3, y - uy * 6 - ux * 3)
  ctx.fillStyle = ctx.strokeStyle
  ctx.fill()
}

/** Slide each label along its line to where it covers the least. */
function placeLabels(nodes: CanvasNode[], links: CanvasLink[]) {
  const taken: Pill[] = []
  for (const l of links) {
    let least = Infinity
    for (const at of [0.5, 0.42, 0.58, 0.34, 0.66, 0.28, 0.72]) {
      const [p] = pillsOf(l, false, at)
      if (!p) break
      const tall = PILL_HEIGHT + (p.extra ? 14 : 0)
      let covers = Math.abs(at - 0.5) // in the middle when all are free
      for (const o of taken) {
        if (Math.abs(o.x - p.x) < (o.width + p.width) / 2 + 3 && Math.abs(o.y - p.y) < tall + 2) covers += 1
      }
      for (const n of nodes) {
        const dx = Math.max(0, Math.abs((n.x ?? 0) - p.x) - p.width / 2)
        const dy = Math.max(0, Math.abs((n.y ?? 0) - p.y) - tall / 2)
        if (Math.hypot(dx, dy) < n.radius + 6) covers += 2
      }
      if (covers >= least) continue
      least = covers
      l.at = at
    }
    taken.push(...pillsOf(l, false))
  }
}

import type { Graph } from '@/lib/api'

/** How each kind of topic is drawn, in the graph and in its legend. */
export type Ring = 'none' | 'line' | 'dashed' | 'dotted' | 'double'
export const KINDS: Record<string, { label: string; ring: Ring; light?: boolean }> = {
  topic: { label: 'Topic', ring: 'none' },
  person: { label: 'Person', ring: 'line' },
  organization: { label: 'Organization', ring: 'dashed' },
  product: { label: 'Product', ring: 'double' },
  place: { label: 'Place', ring: 'dotted' },
  date: { label: 'Date', ring: 'none', light: true },
  money: { label: 'Money', ring: 'line', light: true },
}
export const kindOf = (type: string) => KINDS[type] ?? KINDS.topic

export const NODE = '#142b33'
export const NODE_LIGHT = '#4d6972'
export const EDGE = '#efbe85'
export const EDGE_ON = '#c26a10'

const OPEN_AT_ONCE = 8 // linked topics that one "+" adds

/** Linked topics of each topic, best connected first. */
export function neighbours(graph: Graph): Map<string, string[]> {
  const order = new Map(graph.nodes.map((n, i) => [n.key, i]))
  const near = new Map(graph.nodes.map((n) => [n.key, new Set<string>()]))
  for (const { source, target } of graph.edges) {
    if (source === target) continue
    near.get(source)?.add(target)
    near.get(target)?.add(source)
  }
  return new Map(
    [...near].map(([key, keys]) => [key, [...keys].sort((a, b) => (order.get(a) ?? 0) - (order.get(b) ?? 0))]),
  )
}

/** The topics to start with: the best connected, kept linked to each other where possible. */
export function firstTopics(graph: Graph, near: Map<string, string[]>, count: number): Set<string> {
  const chosen = new Set(graph.nodes.filter((n) => n.named).slice(0, count).map((n) => n.key))
  while (chosen.size < Math.min(count, graph.nodes.length)) {
    const linked = graph.nodes.find((n) => !chosen.has(n.key) && near.get(n.key)?.some((k) => chosen.has(k)))
    const next = linked ?? graph.nodes.find((n) => !chosen.has(n.key))
    if (!next) break
    chosen.add(next.key)
  }
  return chosen
}

/** Add a topic and its next few hidden links. */
export function openTopic(shown: Set<string>, near: Map<string, string[]>, key: string): Set<string> {
  const hidden = (near.get(key) ?? []).filter((k) => !shown.has(k))
  return new Set([...shown, key, ...hidden.slice(0, OPEN_AT_ONCE)])
}

export interface Pair {
  id: string
  source: string
  target: string
  /** What is said about the two; `back`: it reads from target to source. */
  labels: { text: string; back: boolean }[]
}

/** One line for each two linked topics, with everything said about them. */
export function pairs(graph: Graph, shown: Set<string>): Pair[] {
  const found = new Map<string, Pair>()
  for (const e of graph.edges) {
    if (e.source === e.target || !shown.has(e.source) || !shown.has(e.target)) continue
    const other = found.get(JSON.stringify([e.target, e.source]))
    if (other) {
      other.labels.push(...e.labels.map((text) => ({ text, back: true })))
      continue
    }
    const id = JSON.stringify([e.source, e.target])
    found.set(id, { id, source: e.source, target: e.target, labels: e.labels.map((text) => ({ text, back: false })) })
  }
  return [...found.values()]
}

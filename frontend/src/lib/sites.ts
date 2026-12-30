import type { Source } from '@/lib/api'

/** One file or page, or all the pages added from one website. */
export interface SourceGroup {
  key: string
  label: string
  /** Set when it is a website with several pages. */
  site: boolean
  sources: Source[]
}

export function hostOf(url: string) {
  try {
    return new URL(url).hostname.replace(/^www\./, '')
  } catch {
    return url
  }
}

/** Keeps the order; a website takes the place of its first page. */
export function groupSources(sources: Source[]): SourceGroup[] {
  const groups = new Map<string, SourceGroup>()
  for (const s of sources) {
    const host = s.source_type === 'web' && s.url ? hostOf(s.url) : null
    const key = host ? `site:${host}` : s.id
    const group = groups.get(key)
    if (group) group.sources.push(s)
    else groups.set(key, { key, label: host ?? s.doc_name, site: true, sources: [s] })
  }
  return [...groups.values()].map((g) =>
    g.sources.length > 1 ? g : { ...g, key: g.sources[0].id, label: g.sources[0].doc_name, site: false },
  )
}

/** "yearly_plan-final.pdf" → "yearly plan final"; web addresses stay as they are. */
export function shortName(name: string) {
  if (/^https?:\/\//i.test(name)) return name.replace(/^https?:\/\/(www\.)?/i, '').replace(/\/$/, '')
  const short = name
    .replace(/\.(pdf|docx?|xlsx?|pptx?|csv|txt|md|png|jpe?g|webp)$/i, '')
    .replace(/_+/g, ' ')
    .replace(/(?<=\p{L})-+(?=\p{L})/gu, ' ')
    .trim()
  return short || name
}

/** "/product/rose-oil/" → "rose oil"; the front page → "Home page". */
export function pageName(url: string) {
  const { pathname, search } = new URL(url)
  let path = pathname
  try {
    path = decodeURIComponent(pathname)
  } catch {
    // Not valid encoding: show it as it is.
  }
  const last = path.split('/').filter(Boolean).at(-1)
  return (last ? last.replace(/\.(html?|php|aspx?)$/, '').replace(/[-_]+/g, ' ') : 'Home page') + search
}

export interface Section {
  name: string
  pages: string[]
  /** Help, support and policy pages: listed apart and not ticked at first. */
  help: boolean
}

const HELP =
  /(^|-)(help|support|faqs?|polic(y|ies)|terms|conditions|privacy|legal|disclaimer|cookies?|gdpr|refunds?|returns?|shipping|delivery|cancellations?)(-|$)/
const MAX_HELP_WORDS = 5 // "/how-our-oils-help-you-stay-healthy" is an article, not help
const MIN_SECTION = 3 // fewer pages than this go under "Main pages"

/** Sort a website's pages into main pages, its own sections (products, blog...) and help. */
export function sections(pages: string[]): Section[] {
  const main: string[] = []
  const help: string[] = []
  const named = new Map<string, string[]>()
  for (const url of pages) {
    const parts = new URL(url).pathname.toLowerCase().split('/').filter(Boolean)
    if (parts[0] === 'pages') parts.shift() // Shopify keeps its main pages under it
    const first = (parts[0] ?? '').replace(/\.\w+$/, '').replace(/_/g, '-')
    if (HELP.test(first) && first.split('-').length <= MAX_HELP_WORDS) help.push(url)
    else if (parts.length < 2) main.push(url)
    else named.set(first, [...(named.get(first) ?? []), url])
  }
  const own: Section[] = []
  for (const [name, urls] of named) {
    if (urls.length < MIN_SECTION) main.push(...urls)
    else own.push({ name: name.replace(/-+/g, ' '), pages: urls, help: false })
  }
  // Small sections first: with a page limit, a shop's few category pages, which
  // list many products, are picked before its hundreds of product pages.
  own.sort((a, b) => a.pages.length - b.pages.length)
  return [
    { name: 'Main pages', pages: main, help: false },
    ...own,
    { name: 'Help, support and policies', pages: help, help: true },
  ].filter((s) => s.pages.length > 0)
}

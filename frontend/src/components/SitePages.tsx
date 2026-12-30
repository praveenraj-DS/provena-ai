import { ChevronRight, Loader2, X } from 'lucide-react'
import { useState } from 'react'

import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { useAddUrls, useSources } from '@/hooks/queries'
import type { SitePages as Site } from '@/lib/api'
import { pageName, sections } from '@/lib/sites'
import { cn } from '@/lib/utils'

const DEFAULT_LIMIT = 100
const MAX_LIMIT = 250 // MAX_SITE_PAGES on the server

/** The pages found on a website: tick the ones to add. */
export function SitePages({ site, onClose }: { site: Site; onClose: () => void }) {
  const sources = useSources()
  const add = useAddUrls()
  const [filter, setFilter] = useState('')
  const [added] = useState(
    () => new Set((sources.data ?? []).filter((s) => s.status !== 'failed').map((s) => s.url)),
  )
  const [all] = useState(() => sections(site.pages))
  // What is ticked for them, most useful first, until the limit.
  const suggested = all.flatMap((s) => (s.help ? [] : s.pages.filter((p) => !added.has(p))))
  const [limit, setLimit] = useState(DEFAULT_LIMIT)
  const [typed, setTyped] = useState(String(DEFAULT_LIMIT))
  const [ticked, setTicked] = useState(() => new Set(suggested.slice(0, DEFAULT_LIMIT)))
  const [chosenByHand, setChosenByHand] = useState(false)
  const [open, setOpen] = useState<string[]>([])

  const wanted = filter.trim().toLowerCase()
  const shown = all
    .map((s) => ({ ...s, pages: s.pages.filter((p) => `${p} ${pageName(p)}`.toLowerCase().includes(wanted)) }))
    .filter((s) => s.pages.length > 0)

  function tick(pages: string[], on: boolean) {
    setChosenByHand(true)
    const next = new Set(ticked)
    for (const p of pages) {
      if (!on) next.delete(p)
      else if (next.size < limit) next.add(p)
    }
    setTicked(next)
  }

  /** Once they have finished typing: "150" starts as "1". */
  function applyLimit() {
    const number = Math.round(Number(typed))
    const next = typed.trim() && Number.isFinite(number) ? Math.min(Math.max(number, 1), MAX_LIMIT) : limit
    setTyped(String(next))
    if (next === limit) return
    setLimit(next)
    // Their own choice is only ever shortened, never added to.
    setTicked(new Set((chosenByHand ? [...ticked] : suggested).slice(0, next)))
  }

  return (
    <div className="animate-in space-y-3 rounded-xl border p-4 duration-200 fade-in slide-in-from-top-2">
      <div className="flex items-start justify-between gap-2">
        <div>
          <p className="text-sm font-medium">
            {site.total === 1 ? 'Found 1 page' : `Found ${site.total.toLocaleString()} pages`} on {site.host}
          </p>
          <p className="text-xs text-muted-foreground">
            {site.total > site.pages.length
              ? `That is a lot, so these are the first ${site.pages.length}. Tick the ones the chat should know.`
              : 'Tick the ones the chat should know.'}
          </p>
        </div>
        <Button size="icon-sm" variant="ghost" aria-label="Close the page list" onClick={onClose}>
          <X />
        </Button>
      </div>
      <label className="flex flex-wrap items-center gap-2 text-sm">
        Read at most
        <Input
          type="number"
          min={1}
          max={MAX_LIMIT}
          value={typed}
          onChange={(e) => setTyped(e.target.value)}
          onBlur={applyLimit}
          onKeyDown={(e) => e.key === 'Enter' && applyLimit()}
          className="w-20"
          aria-label="Most pages to read"
        />
        pages <span className="text-xs text-muted-foreground">(up to {MAX_LIMIT})</span>
      </label>
      {site.pages.length > 10 && (
        <Input
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
          placeholder="Find a page, e.g. pickle"
          aria-label="Find a page"
        />
      )}
      <div className="max-h-80 space-y-1 overflow-y-auto">
        {shown.length === 0 && <p className="p-2 text-sm text-muted-foreground">No page matches that.</p>}
        {shown.map(({ name, pages, help }) => {
          const on = pages.filter((p) => ticked.has(p)).length
          const isOpen = wanted !== '' || shown.length === 1 || open.includes(name)
          return (
            <div key={name}>
              <div className="flex items-center gap-2 rounded-md px-2 py-1.5 hover:bg-neutral-50">
                <input
                  type="checkbox"
                  aria-label={`All of ${name}`}
                  className="size-4 accent-neutral-900"
                  checked={on === pages.length}
                  ref={(box) => {
                    if (box) box.indeterminate = on > 0 && on < pages.length
                  }}
                  // At the limit a part-ticked group can only be cleared.
                  onChange={(e) => tick(pages, e.target.checked && !(on > 0 && ticked.size >= limit))}
                />
                <button
                  type="button"
                  aria-expanded={isOpen}
                  onClick={() => setOpen((names) => (isOpen ? names.filter((n) => n !== name) : [...names, name]))}
                  className="flex flex-1 items-center gap-1 text-left text-sm font-medium"
                >
                  <span className="first-letter:uppercase">{name}</span>
                  <span className="font-normal text-muted-foreground">
                    ({on} of {pages.length})
                  </span>
                  <ChevronRight className={cn('ml-auto size-4 text-muted-foreground transition-transform', isOpen && 'rotate-90')} />
                </button>
              </div>
              {help && on === 0 && (
                <p className="pl-8 text-xs text-muted-foreground">
                  Left out for now. Tick these if people will ask about things like delivery or refunds.
                </p>
              )}
              {isOpen && (
                <ul className="pl-6">
                  {pages.map((p) => (
                    <li key={p}>
                      <label className="flex cursor-pointer items-center gap-2 rounded-md px-2 py-1 text-sm hover:bg-neutral-50" title={p}>
                        <input
                          type="checkbox"
                          className="size-4 shrink-0 accent-neutral-900"
                          checked={ticked.has(p)}
                          disabled={!ticked.has(p) && ticked.size >= limit}
                          onChange={(e) => tick([p], e.target.checked)}
                        />
                        <span className="min-w-0 truncate first-letter:uppercase">{pageName(p)}</span>
                        {added.has(p) && (
                          <span className="ml-auto shrink-0 text-xs text-muted-foreground">Added · tick to refresh</span>
                        )}
                      </label>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )
        })}
      </div>
      {ticked.size >= limit && ticked.size < site.pages.length && (
        <p role="status" className="text-xs text-amber-700">
          {limit} of {site.pages.length} pages ticked, which is your limit.{' '}
          {limit < MAX_LIMIT ? 'To add others, untick some or raise the number above.' : 'To add others, untick some.'}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <Button
          disabled={ticked.size === 0 || add.isPending}
          onClick={() => add.mutate([...ticked], { onSuccess: onClose })}
        >
          {add.isPending && <Loader2 className="animate-spin" />}
          Add {ticked.size} {ticked.size === 1 ? 'page' : 'pages'}
        </Button>
        <Button variant="ghost" onClick={() => tick(site.pages, ticked.size === 0)}>
          {ticked.size === 0 ? 'Tick all' : 'Untick all'}
        </Button>
      </div>
    </div>
  )
}

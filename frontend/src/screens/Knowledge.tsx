import {
  ArrowDownUp, BookOpen, ChevronRight, ExternalLink, FileSpreadsheet, FileText, Globe, Image, Info, Link2, Loader2,
  MessageCircle, MessageCircleQuestion, Plus, Presentation, RotateCw, Search, Table2, Trash2, Upload, X,
} from 'lucide-react'
import { useRef, useState, type FormEvent, type ReactNode, type RefObject } from 'react'

import { StatusBadge } from '@/components/badges'
import { PageHeader } from '@/components/Shell'
import { SitePages } from '@/components/SitePages'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { useAddUrl, useAddUrls, useDeleteSource, useDeleteSources, useFindPages, useSources } from '@/hooks/queries'
import { ACCEPT, MAX_MB, useUploadFiles } from '@/hooks/useUploadFiles'
import type { Source } from '@/lib/api'
import { shortDate } from '@/lib/format'
import { groupSources, type SourceGroup } from '@/lib/sites'
import { cn } from '@/lib/utils'

/** Adding on top; below it the list, with the chosen document beside it. */
export function KnowledgeScreen() {
  const upload = useUploadFiles()
  const addUrl = useAddUrl()
  const find = useFindPages()
  const sources = useSources()
  const [url, setUrl] = useState('')
  const [picked, setPicked] = useState<string | null>(null)
  const picker = useRef<HTMLInputElement>(null)
  const website = useRef<HTMLInputElement>(null)
  const chooseFiles = () => picker.current?.click()

  const groups = groupSources(sources.data ?? [])
  // Beside the list there is always one open; on a small screen only when chosen.
  const chosen = groups.find((g) => g.key === picked)
  const shown = chosen ?? groups[0]

  return (
    <div className="flex flex-col lg:h-[calc(100svh-2.5rem)] lg:min-h-[640px]">
      <PageHeader title="Knowledge" description="Add files or websites for your assistant to answer from." />
      <input
        ref={picker}
        type="file"
        accept={ACCEPT}
        multiple
        hidden
        onChange={(e) => {
          upload.send(e.target.files)
          e.target.value = ''
        }}
      />
      <div className="mb-4 grid gap-4 lg:grid-cols-3">
        <UploadCard uploading={upload.isPending} onChoose={chooseFiles} onDrop={upload.send} />
        <WebsiteCard url={url} onUrl={setUrl} field={website} addUrl={addUrl} find={find} />
        <Overview groups={groups} loading={sources.isPending} />
      </div>
      <div
        className={cn(
          'grid gap-4 lg:min-h-0 lg:flex-1 lg:grid-rows-[minmax(0,1fr)]',
          shown && !find.data && 'lg:grid-cols-[minmax(0,1fr)_340px]',
        )}
      >
        {find.data ? (
          // The page list needs the room, so it takes the place of the documents.
          <Card className="min-h-0">
            <CardContent className="min-h-0 overflow-y-auto">
              <SitePages
                key={find.submittedAt}
                site={find.data}
                onClose={() => {
                  find.reset()
                  setUrl('')
                }}
              />
            </CardContent>
          </Card>
        ) : (
          <>
            <Documents
              groups={groups}
              loading={sources.isPending}
              error={sources.isError && !sources.data ? sources.error.message : null}
              open={shown?.key}
              onOpen={setPicked}
              onUpload={chooseFiles}
              onWebsite={() => website.current?.focus()}
            />
            {shown && (
              <DetailsPanel key={shown.key} group={shown} overlay={Boolean(chosen)} onClose={() => setPicked(null)} />
            )}
          </>
        )}
      </div>
    </div>
  )
}

function UploadCard({
  uploading,
  onChoose,
  onDrop,
}: {
  uploading: boolean
  onChoose: () => void
  onDrop: (files: FileList) => void
}) {
  const [dragging, setDragging] = useState(false)

  return (
    <button
      type="button"
      onClick={onChoose}
      onDragOver={(e) => {
        e.preventDefault()
        setDragging(true)
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={(e) => {
        e.preventDefault()
        setDragging(false)
        onDrop(e.dataTransfer.files)
      }}
      className={cn(
        'flex items-center gap-4 rounded-xl border-2 border-dashed p-5 text-left transition-colors',
        dragging ? 'border-neutral-900 bg-white' : 'tile border-neutral-400 hover:border-neutral-700',
      )}
    >
      <span className="flex size-12 shrink-0 items-center justify-center rounded-full bg-neutral-900 text-white">
        {uploading ? <Loader2 className="size-5 animate-spin" /> : <Upload className="size-5" />}
      </span>
      <span className="min-w-0 space-y-1">
        <span className="block text-sm font-semibold">Upload files</span>
        <span className="block text-xs leading-relaxed text-muted-foreground">
          Click or drop them here. PDF, Word, Excel, PowerPoint, CSV, text or image, up to {MAX_MB} MB
        </span>
      </span>
    </button>
  )
}

function WebsiteCard({
  url,
  onUrl,
  field,
  addUrl,
  find,
}: {
  url: string
  onUrl: (url: string) => void
  field: RefObject<HTMLInputElement | null>
  addUrl: ReturnType<typeof useAddUrl>
  find: ReturnType<typeof useFindPages>
}) {
  const typed = url.trim()
  const address = /^https?:\/\//i.test(typed) ? typed : `https://${typed}`
  const busy = addUrl.isPending || find.isPending

  function findPages(e: FormEvent) {
    e.preventDefault()
    if (typed && !busy) find.mutate(address)
  }

  return (
    <Card>
      <CardContent>
        <form onSubmit={findPages} className="space-y-2.5">
          <div className="flex items-baseline justify-between gap-2">
            <h2 className="text-sm font-semibold">Add a website</h2>
            <p role="status" className="truncate text-xs text-muted-foreground">
              {find.isPending ? 'Looking for its pages…' : 'Choose its pages, or add one'}
            </p>
          </div>
          <div className="relative">
            <Link2 className="absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
            <Input
              ref={field}
              value={url}
              onChange={(e) => onUrl(e.target.value)}
              placeholder="https://yoursite.com"
              className="pl-8"
              aria-label="Website address"
            />
          </div>
          <div className="grid grid-cols-2 gap-2">
            <Button type="submit" disabled={!typed || busy}>
              {find.isPending ? <Loader2 className="animate-spin" /> : <Globe />} Choose pages
            </Button>
            <Button
              type="button"
              variant="outline"
              disabled={!typed || busy}
              onClick={() => addUrl.mutate(address, { onSuccess: () => onUrl('') })}
            >
              {addUrl.isPending ? <Loader2 className="animate-spin" /> : <Plus />} One page
            </Button>
          </div>
        </form>
      </CardContent>
    </Card>
  )
}

/** How a document is doing: a website is as good as its worst page. */
function stateOf(g: SourceGroup): Source['status'] {
  if (g.sources.some((s) => s.status === 'processing')) return 'processing'
  return g.sources.some((s) => s.status === 'failed') ? 'failed' : 'ready'
}
const chunksOf = (g: SourceGroup) => g.sources.reduce((sum, s) => sum + (s.status === 'ready' ? s.chunk_count : 0), 0)
const isWeb = (g: SourceGroup) => g.sources[0].source_type === 'web'
const needsCheck = (g: SourceGroup) => g.sources.some((s) => s.status === 'failed' || (s.status === 'ready' && s.notice))

const STATES = [
  { state: 'ready', label: 'Ready', color: 'bg-emerald-500' },
  { state: 'processing', label: 'Being read', color: 'bg-amber-400' },
  { state: 'failed', label: 'With a problem', color: 'bg-red-500' },
] as const

function Overview({ groups, loading }: { groups: SourceGroup[]; loading: boolean }) {
  const counts = STATES.map((s) => ({ ...s, count: groups.filter((g) => stateOf(g) === s.state).length }))
  const chunks = groups.reduce((sum, g) => sum + chunksOf(g), 0)
  if (loading) return <Skeleton className="min-h-32 rounded-xl" />

  return (
    <Card>
      <CardContent className="flex h-full flex-col justify-between gap-3">
        <div className="flex items-start justify-between gap-3">
          <h2 className="text-sm font-semibold">Overview</h2>
          <p className="text-xs text-muted-foreground tabular-nums">
            {chunks.toLocaleString()} searchable {chunks === 1 ? 'part' : 'parts'}
          </p>
        </div>
        <p className="flex items-baseline gap-2">
          <span className="text-2xl leading-none font-semibold tabular-nums">{groups.length}</span>
          <span className="text-sm text-muted-foreground">{groups.length === 1 ? 'document' : 'documents'}</span>
        </p>
        <div className="space-y-2">
          <div aria-hidden className="flex h-2 gap-0.5 overflow-hidden rounded-full bg-neutral-200">
            {counts.map((c) => c.count > 0 && <span key={c.state} className={c.color} style={{ flexGrow: c.count }} />)}
          </div>
          <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
            {counts.map((c) => (
              <li key={c.state} className="flex items-center gap-1.5">
                <span aria-hidden className={cn('size-2 rounded-full', c.color)} />
                {c.label} <span className="font-medium text-foreground tabular-nums">{c.count}</span>
              </li>
            ))}
          </ul>
        </div>
      </CardContent>
    </Card>
  )
}

const TABS = [
  { id: 'all', label: 'All', has: () => true },
  { id: 'files', label: 'Files', has: (g: SourceGroup) => !isWeb(g) },
  { id: 'web', label: 'Websites', has: isWeb },
  { id: 'check', label: 'To check', has: needsCheck },
]
const IDEAS_UNTIL = 4 // with fewer documents there is room for ideas

const IDEAS: { icon: typeof Globe; title: string; example: string; website?: boolean }[] = [
  { icon: BookOpen, title: 'A guide or handbook', example: 'How things work, step by step' },
  { icon: MessageCircleQuestion, title: 'Common questions', example: 'What people ask you most often' },
  { icon: Table2, title: 'A list or table', example: 'Prices, dates, rooms or contacts in Excel or CSV' },
  { icon: Globe, title: 'Your website', example: 'Pick the pages your assistant should know', website: true },
]

function Documents({
  groups,
  loading,
  error,
  open,
  onOpen,
  onUpload,
  onWebsite,
}: {
  groups: SourceGroup[]
  loading: boolean
  error: string | null
  /** Its details are beside the list. */
  open?: string
  onOpen: (key: string) => void
  onUpload: () => void
  onWebsite: () => void
}) {
  const [tab, setTab] = useState('all')
  const [query, setQuery] = useState('')
  const [byName, setByName] = useState(false)
  const tabs = TABS.map((t) => ({ ...t, count: groups.filter(t.has).length })).filter((t) => t.id !== 'check' || t.count > 0)
  const current = tabs.find((t) => t.id === tab) ?? tabs[0] // "To check" goes away once it is empty
  const wanted = query.trim().toLowerCase()
  const shown = groups
    .filter(current.has)
    .filter((g) => [g.label, ...g.sources.map((s) => s.doc_name)].some((n) => n.toLowerCase().includes(wanted)))
  if (byName) shown.sort((a, b) => a.label.localeCompare(b.label))

  return (
    <Card className="min-h-0 gap-0 pb-0">
      <CardHeader className="flex flex-wrap items-center gap-3 border-b pb-3">
        <CardTitle className="sr-only">
          <h2>Your documents</h2>
        </CardTitle>
        <div className="flex flex-wrap gap-1 rounded-lg bg-neutral-100 p-1">
          {tabs.map((t) => (
            <button
              key={t.id}
              type="button"
              aria-pressed={t === current}
              onClick={() => setTab(t.id)}
              className={cn(
                'rounded-md px-2.5 py-1 text-xs font-medium transition-colors',
                t === current ? 'bg-white text-foreground shadow-sm' : 'text-neutral-600 hover:text-foreground',
              )}
            >
              {t.label} <span className="text-muted-foreground tabular-nums">{t.count}</span>
            </button>
          ))}
        </div>
        <div className="ml-auto flex w-full items-center gap-2 sm:w-auto">
          <div className="relative flex-1 sm:w-56">
            <Search className="absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
            <Input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Find a document"
              aria-label="Find a document"
              className="pl-8"
            />
          </div>
          <Button variant="outline" onClick={() => setByName(!byName)} title="Change the order">
            <ArrowDownUp /> {byName ? 'Name' : 'Newest'}
          </Button>
        </div>
      </CardHeader>
      <CardContent className="flex min-h-0 flex-1 flex-col overflow-y-auto px-0">
        {loading ? (
          <div className="space-y-2 p-4">
            {[0, 1, 2, 3].map((i) => (
              <Skeleton key={i} className="h-12" />
            ))}
          </div>
        ) : error ? (
          <p className="p-5 text-sm text-destructive">{error}</p>
        ) : groups.length === 0 ? (
          <p className="px-5 pt-5 text-sm text-muted-foreground">
            Nothing here yet. Upload a file or add a website to get started.
          </p>
        ) : shown.length === 0 ? (
          <p className="p-5 text-sm text-muted-foreground">No document matches.</p>
        ) : (
          <>
            <div aria-hidden className={cn(ROW, 'sticky top-0 z-10 hidden bg-neutral-50 py-2 text-xs text-muted-foreground sm:grid')}>
              <span className="col-span-2">Name</span>
              <span>Status</span>
              <span className="hidden text-right md:block">Parts</span>
              <span className="hidden md:block">Added</span>
              <span />
            </div>
            <ul className="divide-y border-b">
              {shown.map((g) => (
                <Row key={g.key} group={g} open={g.key === open} onOpen={() => onOpen(g.key)} />
              ))}
            </ul>
          </>
        )}
        {!loading && !error && groups.length < IDEAS_UNTIL && (
          <section className="flex flex-1 flex-col gap-3 p-5">
            <h3 className="text-xs font-medium text-muted-foreground">Good to add next</h3>
            <div className="grid flex-1 auto-rows-fr gap-3 sm:grid-cols-2">
              {IDEAS.map(({ icon: Icon, title, example, website }) => (
                <button
                  key={title}
                  type="button"
                  onClick={website ? onWebsite : onUpload}
                  className="tile flex min-h-20 items-center gap-3 rounded-xl border p-4 text-left transition-colors hover:border-neutral-500"
                >
                  <span className="flex size-10 shrink-0 items-center justify-center rounded-lg border bg-white">
                    <Icon className="size-5" />
                  </span>
                  <span className="min-w-0">
                    <span className="block text-sm font-medium">{title}</span>
                    <span className="block text-xs text-muted-foreground">{example}</span>
                  </span>
                </button>
              ))}
            </div>
          </section>
        )}
      </CardContent>
    </Card>
  )
}

const ROW =
  'grid grid-cols-[2.25rem_minmax(0,1fr)_auto_1rem] items-center gap-x-3 px-5 sm:grid-cols-[2.25rem_minmax(0,1fr)_7.5rem_1rem] md:grid-cols-[2.25rem_minmax(0,1fr)_7.5rem_3rem_4rem_1rem]'

function Row({ group: g, open, onOpen }: { group: SourceGroup; open: boolean; onOpen: () => void }) {
  return (
    <li>
      <button
        type="button"
        aria-current={open || undefined}
        onClick={onOpen}
        className={cn(
          ROW,
          'w-full border-l-2 py-3 text-left transition-colors',
          open ? 'border-l-transparent lg:border-l-neutral-900 lg:bg-neutral-100/80' : 'border-l-transparent hover:bg-neutral-50',
        )}
      >
        <KindIcon group={g} className="size-9" />
        <span className="min-w-0">
          <span className="block truncate text-sm font-medium" title={g.label}>
            {g.label}
          </span>
          <span className="block text-xs text-muted-foreground">
            {g.site ? `Website · ${g.sources.length} pages` : kindName(g)}
          </span>
        </span>
        <span className="flex items-center gap-1.5">
          <StatusBadge status={stateOf(g)} />
          {stateOf(g) === 'ready' && needsCheck(g) && (
            <Info className="size-4 text-amber-600" aria-label="Has a note" />
          )}
        </span>
        <span className="hidden text-right text-sm tabular-nums md:block">{chunksOf(g) || '–'}</span>
        <span className="hidden text-sm whitespace-nowrap text-muted-foreground md:block">{shortDate(g.sources[0].created_at)}</span>
        <ChevronRight className="size-4 text-muted-foreground" />
      </button>
    </li>
  )
}

const KINDS: Record<string, { name: string; icon: typeof Globe; color: string }> = {
  web: { name: 'Web page', icon: Globe, color: 'bg-sky-50 text-sky-700' },
  pdf: { name: 'PDF', icon: FileText, color: 'bg-red-50 text-red-700' },
  docx: { name: 'Word', icon: FileText, color: 'bg-blue-50 text-blue-700' },
  xlsx: { name: 'Excel', icon: FileSpreadsheet, color: 'bg-emerald-50 text-emerald-700' },
  csv: { name: 'CSV', icon: FileSpreadsheet, color: 'bg-emerald-50 text-emerald-700' },
  txt: { name: 'Text', icon: FileText, color: 'bg-neutral-100 text-neutral-700' },
  pptx: { name: 'PowerPoint', icon: Presentation, color: 'bg-orange-50 text-orange-700' },
  image: { name: 'Image', icon: Image, color: 'bg-violet-50 text-violet-700' },
}
const kindName = (g: SourceGroup) => {
  const type = g.sources[0].source_type
  return KINDS[type]?.name ?? type.toUpperCase()
}

function KindIcon({ group, className }: { group: SourceGroup; className: string }) {
  const { icon: Icon, color } = KINDS[group.sources[0].source_type] ?? { icon: FileText, color: 'bg-neutral-100 text-neutral-700' }
  return (
    <span className={cn('flex shrink-0 items-center justify-center rounded-lg', color, className)}>
      <Icon className="size-1/2" />
    </span>
  )
}

/** Everything about one document or website. Beside the list, or over it on a small screen. */
function DetailsPanel({ group: g, overlay, onClose }: { group: SourceGroup; overlay: boolean; onClose: () => void }) {
  const [confirming, setConfirming] = useState(false)
  const [deleted, setDeleted] = useState(0)
  const [deleting, setDeleting] = useState(0) // how many when it started
  const delOne = useDeleteSource()
  const delAll = useDeleteSources(setDeleted)
  const again = useAddUrls()

  const [first] = g.sources
  const reading = g.sources.filter((s) => s.status === 'processing').length
  const failed = g.sources.filter((s) => s.status === 'failed')
  const usable = g.sources.find((s) => s.status === 'ready')
  const busy = delOne.isPending || delAll.isPending

  function remove() {
    if (!g.site) {
      delOne.mutate(first.id, { onSuccess: onClose, onError: () => setConfirming(false) })
      return
    }
    setDeleted(0)
    setDeleting(g.sources.length)
    delAll.mutate(g.sources.map((s) => s.id), { onSettled: () => setConfirming(false) })
  }

  return (
    <Card
      role="region"
      aria-label="Document details"
      className={cn(
        'min-h-0 gap-0 py-0 lg:static lg:flex lg:rounded-xl',
        overlay ? 'fixed inset-0 z-40 flex animate-in rounded-none duration-200 fade-in' : 'hidden',
      )}
    >
      <div className="flex items-start gap-3 border-b p-4">
        <KindIcon group={g} className="size-10" />
        <div className="min-w-0 flex-1 space-y-1.5">
          <h2 className="text-sm font-semibold break-words">{g.label}</h2>
          <StatusBadge status={stateOf(g)} />
        </div>
        <Button size="icon-sm" variant="ghost" className="lg:hidden" aria-label="Close details" onClick={onClose}>
          <X />
        </Button>
      </div>
      <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto p-4">
        <dl className="grid grid-cols-3 gap-2 text-center">
          <Fact label={g.site ? 'Pages' : 'Type'} value={g.site ? g.sources.length : kindName(g)} />
          <Fact label="Parts" value={chunksOf(g) || '–'} />
          <Fact label="Added" value={shortDate(first.created_at)} />
        </dl>
        {g.site ? (
          <>
            {reading > 0 && (
              <p className="flex items-center gap-2 text-xs text-muted-foreground">
                <Loader2 className="size-3.5 animate-spin" /> {g.sources.length - reading} of {g.sources.length} pages read
              </p>
            )}
            {failed.length > 0 && (
              <Note bad>
                {failed.length} {failed.length === 1 ? 'page' : 'pages'} could not be read.
                <Button
                  size="xs"
                  variant="outline"
                  className="mt-2 flex"
                  disabled={again.isPending}
                  onClick={() => again.mutate(failed.flatMap((s) => (s.url ? [s.url] : [])))}
                >
                  <RotateCw /> Try again
                </Button>
              </Note>
            )}
            <section className="min-h-0">
              <h3 className="text-xs font-medium text-muted-foreground">Pages</h3>
              <ul className="divide-y">
                {g.sources.map((s) => (
                  <PageRow key={s.id} source={s} />
                ))}
              </ul>
            </section>
          </>
        ) : (
          <>
            {first.status === 'failed' && <Note bad>{first.error ?? 'It could not be read.'}</Note>}
            {first.status === 'ready' && first.notice && <Note>{first.notice}</Note>}
            {first.status === 'processing' && <Note>It is being read now. You can ask about it once it is ready.</Note>}
            {first.status === 'ready' && (
              <p className="text-xs leading-relaxed text-muted-foreground">
                Its text is split into {first.chunk_count} {first.chunk_count === 1 ? 'part' : 'parts'}. For each question the
                assistant reads the parts that fit best and shows them under its answer.
              </p>
            )}
            {first.url && (
              <a href={first.url} target="_blank" rel="noreferrer" className="flex items-center gap-1.5 text-sm font-medium hover:underline">
                <ExternalLink className="size-4" /> Open the page
              </a>
            )}
          </>
        )}
      </div>
      <div className="flex items-center gap-2 border-t p-4">
        {delAll.isPending ? (
          <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
            <Loader2 className="size-4 animate-spin" /> Deleting {deleted} of {deleting}
          </p>
        ) : confirming ? (
          <Confirm
            label={g.site ? `Delete all ${g.sources.length} pages` : 'Delete'}
            pending={busy}
            onCancel={() => setConfirming(false)}
            onDelete={remove}
          />
        ) : (
          <>
            {usable && (
              <Button asChild className="flex-1">
                <a href={`#/chat/about:${encodeURIComponent(usable.id)}`}>
                  <MessageCircle /> Ask about it
                </a>
              </Button>
            )}
            <Button
              variant="outline"
              className={cn(!usable && 'flex-1')}
              aria-label={`Delete ${g.label}`}
              onClick={() => setConfirming(true)}
            >
              <Trash2 /> {!usable && 'Delete'}
            </Button>
          </>
        )}
      </div>
    </Card>
  )
}

function Fact({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="tile flex flex-col-reverse rounded-lg border px-1 py-2.5">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="truncate text-sm font-semibold tabular-nums">{value}</dd>
    </div>
  )
}

function Note({ bad = false, children }: { bad?: boolean; children: ReactNode }) {
  return (
    <div
      className={cn(
        'rounded-lg border p-3 text-xs leading-relaxed break-words',
        bad ? 'border-red-200 bg-red-50 text-red-800' : 'border-amber-200 bg-amber-50 text-amber-900',
      )}
    >
      {children}
    </div>
  )
}

function PageRow({ source: s }: { source: Source }) {
  const del = useDeleteSource()
  const [confirming, setConfirming] = useState(false)
  return (
    <li className="flex flex-wrap items-center gap-2 py-2 pr-1 text-sm">
      <div className="min-w-32 flex-1">
        <SourceName source={s} />
      </div>
      <SourceStatus source={s} />
      {confirming ? (
        <Confirm
          label="Delete"
          pending={del.isPending}
          onCancel={() => setConfirming(false)}
          onDelete={() => del.mutate(s.id, { onSettled: () => setConfirming(false) })}
        />
      ) : (
        <Button size="icon-sm" variant="ghost" aria-label={`Delete ${s.doc_name}`} onClick={() => setConfirming(true)}>
          <Trash2 />
        </Button>
      )}
    </li>
  )
}

function SourceName({ source: s }: { source: Source }) {
  if (!s.url)
    return (
      <p className="truncate text-sm font-medium" title={s.doc_name}>
        {s.doc_name}
      </p>
    )
  return (
    <a
      href={s.url}
      target="_blank"
      rel="noreferrer"
      title={s.url}
      className="flex min-w-0 items-center gap-1 text-sm font-medium hover:underline"
    >
      <span className="truncate">{s.doc_name}</span>
      <ExternalLink className="size-3 shrink-0 text-muted-foreground" />
    </a>
  )
}

/** Its badge, with the problem or note behind it. */
function SourceStatus({ source: s }: { source: Source }) {
  const note = s.status === 'failed' ? s.error : s.status === 'ready' ? s.notice : null
  if (!note) return <StatusBadge status={s.status} />
  return (
    <Tooltip>
      <TooltipTrigger className="inline-flex items-center gap-1.5">
        <StatusBadge status={s.status} />
        <Info className="size-4 text-amber-600" aria-label="Note about this document" />
      </TooltipTrigger>
      <TooltipContent className="max-w-xs">{note}</TooltipContent>
    </Tooltip>
  )
}

function Confirm({ label, pending = false, onDelete, onCancel }: {
  label: string
  pending?: boolean
  onDelete: () => void
  onCancel: () => void
}) {
  return (
    <div className="ml-auto flex gap-1">
      <Button size="sm" variant="destructive" disabled={pending} onClick={onDelete}>
        {pending ? <Loader2 className="animate-spin" /> : label}
      </Button>
      <Button size="sm" variant="ghost" onClick={onCancel}>
        Cancel
      </Button>
    </div>
  )
}

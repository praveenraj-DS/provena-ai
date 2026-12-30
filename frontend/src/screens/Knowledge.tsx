import { ChevronRight, ExternalLink, Globe, Info, Link2, Loader2, Plus, RotateCw, Trash2, Upload } from 'lucide-react'
import { useRef, useState, type DragEvent, type FormEvent } from 'react'

import { StatusBadge, TypeBadge } from '@/components/badges'
import { PageHeader } from '@/components/Shell'
import { SitePages } from '@/components/SitePages'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { useAddUrl, useAddUrls, useDeleteSource, useDeleteSources, useFindPages, useSources } from '@/hooks/queries'
import { ACCEPT, MAX_MB, useUploadFiles } from '@/hooks/useUploadFiles'
import type { Source } from '@/lib/api'
import { shortDate } from '@/lib/format'
import { groupSources, type SourceGroup } from '@/lib/sites'
import { cn } from '@/lib/utils'

export function KnowledgeScreen() {
  return (
    <>
      <PageHeader
        title="Knowledge"
        description="Your own documents: nobody else who signs in can see them. Add some, then ask about them in a new chat."
      />
      <div className="space-y-4">
        <AddKnowledge />
        <SourcesCard />
      </div>
    </>
  )
}

function AddKnowledge() {
  const upload = useUploadFiles()
  const addUrl = useAddUrl()
  const find = useFindPages()
  const input = useRef<HTMLInputElement>(null)
  const [dragging, setDragging] = useState(false)
  const [url, setUrl] = useState('')

  function onDrop(e: DragEvent) {
    e.preventDefault()
    setDragging(false)
    upload.send(e.dataTransfer.files)
  }

  const typed = url.trim()
  const address = /^https?:\/\//i.test(typed) ? typed : `https://${typed}`
  const busy = addUrl.isPending || find.isPending

  function findPages(e: FormEvent) {
    e.preventDefault()
    if (typed && !busy) find.mutate(address)
  }

  return (
    <Card>
      <CardContent className="space-y-3">
        <div className="grid items-center gap-3 lg:grid-cols-[2fr_3fr] lg:gap-4">
          <button
            type="button"
            onClick={() => input.current?.click()}
            onDragOver={(e) => {
              e.preventDefault()
              setDragging(true)
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={onDrop}
            className={cn(
              'flex w-full items-center gap-3 rounded-xl border-2 border-dashed px-4 py-3 text-left transition-colors',
              dragging ? 'border-neutral-900 bg-neutral-50' : 'border-neutral-200 hover:border-neutral-400',
            )}
          >
            <span className="flex size-9 shrink-0 items-center justify-center rounded-full bg-neutral-100">
              {upload.isPending ? <Loader2 className="size-5 animate-spin" /> : <Upload className="size-5" />}
            </span>
            <span>
            <span className="block text-sm font-medium">Click to upload or drag and drop</span>
            <span className="block text-xs text-muted-foreground">PDF, Word, Excel, PowerPoint, CSV, text or image · up to{'\u00a0'}{MAX_MB}{'\u00a0'}MB</span>
            </span>
          </button>
          <input
            ref={input}
            type="file"
            accept={ACCEPT}
            multiple
            hidden
            onChange={(e) => {
              upload.send(e.target.files)
              e.target.value = ''
            }}
          />
          <form onSubmit={findPages} className="flex flex-wrap gap-2">
            <div className="relative min-w-52 flex-1">
              <Link2 className="absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
              <Input
                value={url}
                onChange={(e) => setUrl(e.target.value)}
                placeholder="Or add a website, e.g. https://yoursite.com"
                className="pl-8"
                aria-label="Website address"
              />
            </div>
            <Button type="submit" disabled={!typed || busy}>
              {find.isPending ? <Loader2 className="animate-spin" /> : <Globe />} Analyze website
            </Button>
            <Button
              type="button"
              variant="outline"
              disabled={!typed || busy}
              onClick={() => addUrl.mutate(address, { onSuccess: () => setUrl('') })}
            >
              {addUrl.isPending ? <Loader2 className="animate-spin" /> : <Plus />} Only this page
            </Button>
          </form>
        </div>
        {find.isPending && (
          <p role="status" className="text-sm text-muted-foreground">
            Looking for the pages of this website…
          </p>
        )}
        {find.data && (
          <SitePages
            key={find.submittedAt}
            site={find.data}
            onClose={() => {
              find.reset()
              setUrl('')
            }}
          />
        )}
      </CardContent>
    </Card>
  )
}

function SourcesCard() {
  const sources = useSources()
  const list = sources.data ?? []

  return (
    <Card>
      <CardHeader>
        <CardTitle>
          Sources{' '}
          {list.length > 0 && <span className="font-normal text-muted-foreground">({list.length})</span>}
        </CardTitle>
      </CardHeader>
      <CardContent>
        {sources.isPending ? (
          <div className="space-y-2">
            {[0, 1, 2].map((i) => (
              <Skeleton key={i} className="h-10" />
            ))}
          </div>
        ) : sources.isError && !sources.data ? (
          <p className="text-sm text-destructive">{sources.error.message}</p>
        ) : list.length === 0 ? (
          <div className="rounded-lg border border-dashed p-5 text-center text-sm text-muted-foreground">
            No sources yet. Upload a price list, FAQ or product sheet to get started.
          </div>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Name</TableHead>
                <TableHead>Type</TableHead>
                <TableHead>Status</TableHead>
                <TableHead className="text-right">Chunks</TableHead>
                <TableHead>Added</TableHead>
                <TableHead className="w-10" />
              </TableRow>
            </TableHeader>
            <TableBody>
              {groupSources(list).map((g) =>
                g.site ? <SiteRows key={g.key} group={g} /> : <SourceRow key={g.key} source={g.sources[0]} />,
              )}
            </TableBody>
          </Table>
        )}
      </CardContent>
    </Card>
  )
}

/** A website as one row; its pages open under it. */
function SiteRows({ group }: { group: SourceGroup }) {
  const [open, setOpen] = useState(false)
  const [confirming, setConfirming] = useState(false)
  const [deleted, setDeleted] = useState(0)
  const [deleting, setDeleting] = useState(0) // how many when it started
  const del = useDeleteSources(setDeleted)
  const again = useAddUrls()

  const pages = group.sources
  const reading = pages.filter((s) => s.status === 'processing').length
  const failed = pages.filter((s) => s.status === 'failed')

  return (
    <>
      <TableRow>
        <TableCell className="max-w-[420px]">
          <button
            type="button"
            aria-expanded={open}
            onClick={() => setOpen(!open)}
            className="flex max-w-full items-center gap-2 text-left"
          >
            <Globe className="size-4 shrink-0 text-muted-foreground" />
            <span className="truncate font-medium">{group.label}</span>
            <span className="shrink-0 text-muted-foreground">{pages.length} pages</span>
            <ChevronRight className={cn('size-4 shrink-0 text-muted-foreground transition-transform', open && 'rotate-90')} />
          </button>
        </TableCell>
        <TableCell>
          <TypeBadge type="web" />
        </TableCell>
        <TableCell>
          {reading > 0 ? (
            <span className="inline-flex items-center gap-1.5 text-sm text-muted-foreground">
              <Loader2 className="size-3.5 animate-spin" /> {pages.length - reading} of {pages.length} read
            </span>
          ) : failed.length > 0 ? (
            <span className="inline-flex items-center gap-1.5 text-sm text-amber-700">
              {failed.length} could not be read
              <Button
                size="xs"
                variant="outline"
                disabled={again.isPending}
                onClick={() => again.mutate(failed.flatMap((s) => (s.url ? [s.url] : [])))}
              >
                <RotateCw /> Try again
              </Button>
            </span>
          ) : (
            <StatusBadge status="ready" />
          )}
        </TableCell>
        <TableCell className="text-right tabular-nums">
          {pages.reduce((sum, s) => sum + s.chunk_count, 0)}
        </TableCell>
        <TableCell className="text-muted-foreground">{shortDate(pages[0].created_at)}</TableCell>
        <TableCell className="text-right">
          {del.isPending ? (
            <span role="status" className="inline-flex items-center gap-1.5 text-xs whitespace-nowrap text-muted-foreground">
              <Loader2 className="size-3.5 animate-spin" /> Deleting {deleted} of {deleting}
            </span>
          ) : confirming ? (
            <div className="flex justify-end gap-1">
              <Button
                size="xs"
                variant="destructive"
                onClick={() => {
                  setDeleted(0)
                  setDeleting(pages.length)
                  setConfirming(false)
                  del.mutate(pages.map((s) => s.id))
                }}
              >
                Delete all {pages.length} pages
              </Button>
              <Button size="xs" variant="ghost" onClick={() => setConfirming(false)}>
                Cancel
              </Button>
            </div>
          ) : (
            <Button
              size="icon-sm"
              variant="ghost"
              aria-label={`Delete all pages of ${group.label}`}
              onClick={() => setConfirming(true)}
            >
              <Trash2 />
            </Button>
          )}
        </TableCell>
      </TableRow>
      {open && pages.map((s) => <SourceRow key={s.id} source={s} />)}
    </>
  )
}

function SourceRow({ source: s }: { source: Source }) {
  const del = useDeleteSource()
  const [confirming, setConfirming] = useState(false)

  return (
    <TableRow>
      <TableCell className="max-w-[420px]">
        <div className="flex items-center gap-2">
          {s.source_type === 'web' && <Globe className="size-4 shrink-0 text-muted-foreground" />}
          {s.url ? (
            <a href={s.url} target="_blank" rel="noreferrer" className="truncate hover:underline" title={s.url}>
              {s.doc_name} <ExternalLink className="inline size-3 text-muted-foreground" />
            </a>
          ) : (
            <span className="truncate font-medium" title={s.doc_name}>
              {s.doc_name}
            </span>
          )}
        </div>
      </TableCell>
      <TableCell>
        <TypeBadge type={s.source_type} />
      </TableCell>
      <TableCell>
        {s.status === 'failed' && s.error ? (
          <Tooltip>
            <TooltipTrigger>
              <StatusBadge status={s.status} />
            </TooltipTrigger>
            <TooltipContent className="max-w-xs">{s.error}</TooltipContent>
          </Tooltip>
        ) : s.status === 'ready' && s.notice ? (
          <Tooltip>
            <TooltipTrigger className="inline-flex items-center gap-1.5">
              <StatusBadge status={s.status} />
              <Info className="size-4 text-amber-600" aria-label="Note about this source" />
            </TooltipTrigger>
            <TooltipContent className="max-w-xs">{s.notice}</TooltipContent>
          </Tooltip>
        ) : (
          <StatusBadge status={s.status} />
        )}
      </TableCell>
      <TableCell className="text-right tabular-nums">{s.status === 'ready' ? s.chunk_count : '–'}</TableCell>
      <TableCell className="text-muted-foreground">{shortDate(s.created_at)}</TableCell>
      <TableCell className="text-right">
        {confirming ? (
          <div className="flex justify-end gap-1">
            <Button
              size="xs"
              variant="destructive"
              disabled={del.isPending}
              onClick={() => del.mutate(s.id, { onSettled: () => setConfirming(false) })}
            >
              {del.isPending ? <Loader2 className="animate-spin" /> : 'Delete'}
            </Button>
            <Button size="xs" variant="ghost" onClick={() => setConfirming(false)}>
              Cancel
            </Button>
          </div>
        ) : (
          <Button
            size="icon-sm"
            variant="ghost"
            aria-label={`Delete ${s.doc_name}`}
            onClick={() => setConfirming(true)}
          >
            <Trash2 />
          </Button>
        )}
      </TableCell>
    </TableRow>
  )
}

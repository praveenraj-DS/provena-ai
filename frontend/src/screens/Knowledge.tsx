import { ExternalLink, Globe, Info, Link2, Loader2, Plus, Trash2, Upload } from 'lucide-react'
import { useRef, useState, type DragEvent, type FormEvent } from 'react'
import { toast } from 'sonner'

import { StatusBadge, TypeBadge } from '@/components/badges'
import { PageHeader } from '@/components/Shell'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { useAddUrl, useDeleteSource, useSources, useUpload } from '@/hooks/queries'
import type { Source } from '@/lib/api'
import { shortDate } from '@/lib/format'
import { cn } from '@/lib/utils'

const ACCEPT = '.pdf,.docx,.xlsx,.pptx,.csv,.txt,.md,.png,.jpg,.jpeg,.webp'
const MAX_MB = 10

export function KnowledgeScreen() {
  return (
    <>
      <PageHeader
        title="Knowledge"
        description="Your own documents: nobody else who signs in can see them. Add some, then try them with the chat button in the corner."
      />
      <div className="space-y-4">
        <AddKnowledge />
        <SourcesCard />
      </div>
    </>
  )
}

function AddKnowledge() {
  const upload = useUpload()
  const addUrl = useAddUrl()
  const input = useRef<HTMLInputElement>(null)
  const [dragging, setDragging] = useState(false)
  const [url, setUrl] = useState('')

  function sendFiles(files: FileList | null) {
    for (const file of Array.from(files ?? [])) {
      if (file.size > MAX_MB * 1024 * 1024) toast.error(`${file.name} is larger than ${MAX_MB} MB.`)
      else upload.mutate(file)
    }
  }

  function onDrop(e: DragEvent) {
    e.preventDefault()
    setDragging(false)
    sendFiles(e.dataTransfer.files)
  }

  function submitUrl(e: FormEvent) {
    e.preventDefault()
    const value = url.trim()
    if (!value) return
    addUrl.mutate(/^https?:\/\//i.test(value) ? value : `https://${value}`, {
      onSuccess: () => setUrl(''),
    })
  }

  return (
    <Card>
      <CardContent className="space-y-4">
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
            'flex w-full flex-col items-center justify-center gap-2 rounded-xl border-2 border-dashed px-6 py-8 text-center transition-colors',
            dragging ? 'border-neutral-900 bg-neutral-50' : 'border-neutral-200 hover:border-neutral-400',
          )}
        >
          <span className="flex size-10 items-center justify-center rounded-full bg-neutral-100">
            {upload.isPending ? <Loader2 className="size-5 animate-spin" /> : <Upload className="size-5" />}
          </span>
          <span className="text-sm font-medium">Click to upload or drag and drop</span>
          <span className="text-xs text-muted-foreground">PDF, Word, Excel, PowerPoint, CSV, text or image · up to {MAX_MB} MB</span>
        </button>
        <input
          ref={input}
          type="file"
          accept={ACCEPT}
          multiple
          hidden
          onChange={(e) => {
            sendFiles(e.target.files)
            e.target.value = ''
          }}
        />
        <form onSubmit={submitUrl} className="flex gap-2">
          <div className="relative flex-1">
            <Link2 className="absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
            <Input
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              placeholder="Or add a web page, e.g. https://yoursite.com/pricing"
              className="pl-8"
              aria-label="Web page address"
            />
          </div>
          <Button type="submit" disabled={!url.trim() || addUrl.isPending}>
            {addUrl.isPending ? <Loader2 className="animate-spin" /> : <Plus />} Add URL
          </Button>
        </form>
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
          <div className="rounded-lg border border-dashed p-8 text-center text-sm text-muted-foreground">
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
              {list.map((s) => (
                <SourceRow key={s.id} source={s} />
              ))}
            </TableBody>
          </Table>
        )}
      </CardContent>
    </Card>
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

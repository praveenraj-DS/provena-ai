import { Download, Mail, Phone, Search, Sparkles } from 'lucide-react'
import { useMemo, useState } from 'react'

import { ScoreBadge } from '@/components/badges'
import { PageHeader } from '@/components/Shell'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from '@/components/ui/sheet'
import { Skeleton } from '@/components/ui/skeleton'
import { Switch } from '@/components/ui/switch'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { useLeads } from '@/hooks/queries'
import type { Lead } from '@/lib/api'
import { download, HOT_SCORE, shortDate, timeAgo, toCsv } from '@/lib/format'

export function LeadsScreen() {
  const [hotOnly, setHotOnly] = useState(false)
  const [search, setSearch] = useState('')
  const [selected, setSelected] = useState<Lead | null>(null)
  const leads = useLeads(hotOnly ? HOT_SCORE : 0)

  const rows = useMemo(() => {
    const q = search.trim().toLowerCase()
    const list = leads.data ?? []
    if (!q) return list
    return list.filter((l) =>
      [l.name, l.email, l.phone, l.interest].some((v) => v?.toLowerCase().includes(q)),
    )
  }, [leads.data, search])

  function exportCsv() {
    const columns = ['name', 'email', 'phone', 'interest', 'score', 'created_at', 'updated_at']
    const date = new Date().toISOString().slice(0, 10)
    download(`provena-leads-${date}.csv`, toCsv(rows as unknown as Record<string, unknown>[], columns))
  }

  return (
    <>
      <PageHeader
        title="Leads"
        description="People who left their details in your chat. Only you see them. Score: email 30 · phone 20 · interest 20 · buying intent 30."
        actions={
          <Button variant="outline" onClick={exportCsv} disabled={rows.length === 0}>
            <Download /> Export CSV
          </Button>
        }
      />

      <Card>
        <CardContent className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="relative w-full max-w-xs">
              <Search className="absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
              <Input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search name, email, phone…"
                className="pl-8"
                aria-label="Search leads"
              />
            </div>
            <div className="flex items-center gap-2">
              <Switch id="hot-only" checked={hotOnly} onCheckedChange={setHotOnly} />
              <Label htmlFor="hot-only">Hot only ({HOT_SCORE}+)</Label>
            </div>
          </div>

          {leads.isPending ? (
            <div className="space-y-2">
              {[0, 1, 2, 3].map((i) => (
                <Skeleton key={i} className="h-10" />
              ))}
            </div>
          ) : leads.isError && !leads.data ? (
            <p className="text-sm text-destructive">{leads.error.message}</p>
          ) : rows.length === 0 ? (
            <div className="rounded-lg border border-dashed p-10 text-center text-sm text-muted-foreground">
              {search || hotOnly
                ? 'No leads match.'
                : 'No leads yet. Try it: ask about a price in the chat, then fill in the contact form.'}
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Name</TableHead>
                  <TableHead>Email</TableHead>
                  <TableHead className="hidden md:table-cell">Phone</TableHead>
                  <TableHead className="hidden lg:table-cell">Interest</TableHead>
                  <TableHead>Score</TableHead>
                  <TableHead>Added</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {rows.map((l) => (
                  <TableRow
                    key={l.id}
                    onClick={() => setSelected(l)}
                    onKeyDown={(e) => e.key === 'Enter' && setSelected(l)}
                    tabIndex={0}
                    className="cursor-pointer"
                  >
                    <TableCell className="font-medium">{l.name}</TableCell>
                    <TableCell className="text-muted-foreground">{l.email}</TableCell>
                    <TableCell className="hidden text-muted-foreground md:table-cell">{l.phone ?? '–'}</TableCell>
                    <TableCell className="hidden max-w-[240px] truncate text-muted-foreground lg:table-cell">
                      {l.interest ?? '–'}
                    </TableCell>
                    <TableCell>
                      <ScoreBadge score={l.score} />
                    </TableCell>
                    <TableCell className="text-muted-foreground">{shortDate(l.created_at)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      <LeadSheet lead={selected} onClose={() => setSelected(null)} />
    </>
  )
}

function LeadSheet({ lead, onClose }: { lead: Lead | null; onClose: () => void }) {
  return (
    <Sheet open={lead !== null} onOpenChange={(open) => !open && onClose()}>
      <SheetContent className="w-full sm:max-w-md">
        {lead && (
          <>
            <SheetHeader>
              <SheetTitle className="text-xl">{lead.name}</SheetTitle>
              <SheetDescription>
                First contact {timeAgo(lead.created_at)} · updated {timeAgo(lead.updated_at)}
              </SheetDescription>
            </SheetHeader>
            <div className="space-y-6 px-4">
              <ScoreBadge score={lead.score} className="h-6 px-2.5 text-sm" />
              <div className="space-y-3 text-sm">
                <a href={`mailto:${lead.email}`} className="flex items-center gap-3 hover:underline">
                  <Mail className="size-4 text-muted-foreground" /> {lead.email}
                </a>
                {lead.phone ? (
                  <a href={`tel:${lead.phone}`} className="flex items-center gap-3 hover:underline">
                    <Phone className="size-4 text-muted-foreground" /> {lead.phone}
                  </a>
                ) : (
                  <p className="flex items-center gap-3 text-muted-foreground">
                    <Phone className="size-4" /> No phone given
                  </p>
                )}
              </div>
              <div className="space-y-1.5">
                <p className="flex items-center gap-2 text-xs font-medium tracking-wide text-muted-foreground uppercase">
                  <Sparkles className="size-3.5" /> Interested in
                </p>
                <p className="rounded-lg bg-neutral-50 p-3 text-sm">{lead.interest ?? 'Not stated'}</p>
              </div>
              <Button asChild className="w-full">
                <a href={`mailto:${lead.email}`}>
                  <Mail /> Email {lead.name.split(' ')[0]}
                </a>
              </Button>
            </div>
          </>
        )}
      </SheetContent>
    </Sheet>
  )
}

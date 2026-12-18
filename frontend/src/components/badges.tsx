import { Loader2 } from 'lucide-react'

import { Badge } from '@/components/ui/badge'
import type { SourceStatus } from '@/lib/api'
import { temperature } from '@/lib/format'
import { cn } from '@/lib/utils'

const tone = {
  green: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  amber: 'bg-amber-50 text-amber-700 border-amber-200',
  red: 'bg-red-50 text-red-700 border-red-200',
  blue: 'bg-sky-50 text-sky-700 border-sky-200',
  grey: 'bg-neutral-100 text-neutral-600 border-neutral-200',
}

export function StatusBadge({ status }: { status: SourceStatus }) {
  if (status === 'processing') {
    return (
      <Badge variant="outline" className={tone.amber}>
        <Loader2 className="animate-spin" /> Processing
      </Badge>
    )
  }
  return (
    <Badge variant="outline" className={status === 'ready' ? tone.green : tone.red}>
      {status === 'ready' ? 'Ready' : 'Failed'}
    </Badge>
  )
}

export function ScoreBadge({ score, className }: { score: number; className?: string }) {
  const t = temperature(score)
  const style = { hot: tone.red, warm: tone.amber, cold: tone.grey }[t]
  const label = { hot: 'Hot', warm: 'Warm', cold: 'Cold' }[t]
  return (
    <Badge variant="outline" className={cn(style, 'tabular-nums', className)}>
      {label} · {score}
    </Badge>
  )
}

export function TypeBadge({ type }: { type: string }) {
  return (
    <Badge variant="outline" className={cn(tone.blue, 'uppercase')}>
      {type}
    </Badge>
  )
}

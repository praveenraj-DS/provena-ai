import { Sparkles } from 'lucide-react'

export function Logo() {
  return (
    <div className="flex items-center gap-2">
      <div className="flex size-7 items-center justify-center rounded-lg bg-neutral-900 text-white">
        <Sparkles className="size-4" />
      </div>
      <span className="font-semibold tracking-tight">Provena</span>
    </div>
  )
}

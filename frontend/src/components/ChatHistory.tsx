import { Search, SquarePen, Trash2 } from 'lucide-react'
import { useState } from 'react'

import { useChats, useDeleteChat } from '@/hooks/queries'
import { cn } from '@/lib/utils'

export function NewChatButton({ active, onClick }: { active: boolean; onClick: () => void }) {
  return (
    <button
      onClick={onClick}
      aria-current={active ? 'page' : undefined}
      className={cn(
        'flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm font-medium transition-colors',
        active ? 'bg-neutral-900 text-white' : 'bg-neutral-100 hover:bg-neutral-200',
      )}
    >
      <SquarePen className="size-4" /> New chat
    </button>
  )
}

/** This person's saved chats, newest first. */
export function ChatHistory({
  current,
  onOpen,
  onDeleted,
}: {
  current: string | null
  onOpen?: () => void
  onDeleted: (id: string) => void
}) {
  const chats = useChats()
  const remove = useDeleteChat()
  const [query, setQuery] = useState('')
  const [confirming, setConfirming] = useState<string | null>(null)
  const all = chats.data ?? []
  const wanted = query.trim().toLowerCase()
  const shown = all.filter((c) => c.title.toLowerCase().includes(wanted))

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <p className="px-2 pb-1 text-[11px] font-medium tracking-wide text-muted-foreground uppercase">Your chats</p>
      {all.length > 5 && (
        <div className="relative mb-1 shrink-0">
          <Search className="absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search chats"
            aria-label="Search chats"
            className="h-8 w-full rounded-lg border bg-white pr-2 pl-8 text-sm outline-none focus:border-neutral-400"
          />
        </div>
      )}
      <div className="min-h-0 flex-1 overflow-y-auto">
        {chats.isError && !chats.data ? (
          <p className="px-2 text-xs text-destructive">{chats.error.message}</p>
        ) : shown.length === 0 && !chats.isPending ? (
          <p className="px-2 text-xs text-muted-foreground">
            {wanted ? 'No chat matches.' : 'Your chats will be saved here.'}
          </p>
        ) : null}
        <ul className="space-y-0.5">
          {shown.map((c) =>
            confirming === c.id ? (
              <li key={c.id} className="flex items-center gap-1 rounded-lg bg-red-50 px-2 py-1 text-xs">
                <span className="flex-1">Delete this chat?</span>
                <button
                  autoFocus
                  onClick={() => {
                    setConfirming(null)
                    remove.mutate(c.id, { onSuccess: () => onDeleted(c.id) })
                  }}
                  className="rounded px-1.5 py-1 font-medium text-red-700 hover:bg-red-100"
                >
                  Delete
                </button>
                <button onClick={() => setConfirming(null)} className="rounded px-1.5 py-1 hover:bg-red-100">
                  Keep
                </button>
              </li>
            ) : (
              <li
                key={c.id}
                className={cn(
                  'group flex items-center rounded-lg text-sm hover:bg-neutral-100',
                  current === c.id && 'bg-neutral-100 font-medium',
                )}
              >
                <a
                  href={`#/chat/${c.id}`}
                  onClick={onOpen}
                  title={c.title}
                  aria-current={current === c.id ? 'page' : undefined}
                  className="min-w-0 flex-1 truncate py-1.5 pl-2.5"
                >
                  {c.title}
                </a>
                <button
                  onClick={() => setConfirming(c.id)}
                  aria-label={`Delete chat: ${c.title}`}
                  className="p-1.5 text-muted-foreground hover:text-red-600 focus-visible:opacity-100 md:opacity-0 md:group-hover:opacity-100"
                >
                  <Trash2 className="size-3.5" />
                </button>
              </li>
            ),
          )}
        </ul>
      </div>
    </div>
  )
}

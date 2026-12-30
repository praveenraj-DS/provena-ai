import {
  BookOpen, ChevronsUpDown, History, Home, LogOut, Menu, MessageCircle, MessageCircleQuestion, Network, Settings, Users, X,
} from 'lucide-react'
import { useState, type ReactNode } from 'react'

import { ChatHistory, NewChatButton } from '@/components/ChatHistory'
import { Logo } from '@/components/Logo'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { useAnswers, useHealth } from '@/hooks/queries'
import type { SessionUser } from '@/lib/api'
import { cn } from '@/lib/utils'

export type Screen = 'chat' | 'home' | 'knowledge' | 'answers' | 'graph' | 'leads' | 'settings'

const NAV: { id: Screen; label: string; icon: typeof Home; hint: string }[] = [
  { id: 'home', label: 'Home', icon: Home, hint: 'Overview' },
  { id: 'knowledge', label: 'Knowledge', icon: BookOpen, hint: 'Documents and web pages' },
  { id: 'answers', label: 'Answers', icon: MessageCircleQuestion, hint: 'Missing and quick answers' },
  { id: 'graph', label: 'Graph', icon: Network, hint: 'Topics and links' },
  { id: 'leads', label: 'Leads', icon: Users, hint: 'Captured contacts' },
  { id: 'settings', label: 'Settings', icon: Settings, hint: 'How the assistant talks' },
]

export function Shell({
  screen,
  chatId,
  onNewChat,
  graph,
  user,
  onSignOut,
  children,
}: {
  screen: Screen
  /** The saved chat that is open; null: a new one, or another screen. */
  chatId: string | null
  onNewChat: () => void
  /** Whether the Graph screen is set up on this server. */
  graph: boolean
  /** Absent when signed in with the admin key. */
  user?: SessionUser
  onSignOut: () => void
  children: ReactNode
}) {
  const nav = NAV.filter((item) => item.id !== 'graph' || graph)
  const [historyOpen, setHistoryOpen] = useState(false) // small screens only
  const onDeleted = (id: string) => {
    if (id === chatId) onNewChat()
  }
  const missing = useAnswers().data?.missing.length ?? 0
  const health = useHealth()
  const mongoUp = health.data?.mongo === 'up'
  const apiUp = health.isSuccess

  return (
    <div className="flex min-h-svh page-shade text-neutral-900">
      <aside className="sticky top-0 hidden h-svh w-60 shrink-0 flex-col border-r bg-white md:flex">
        <div className="px-5 py-4">
          <Logo />
        </div>
        <div className="px-3 pb-4">
          <NewChatButton active={screen === 'chat' && chatId === null} onClick={onNewChat} />
        </div>
        <nav className="space-y-1 px-3 pb-5">
          <p className="px-2 pb-1.5 text-xs font-medium text-muted-foreground">
            Workspace
          </p>
          {nav.map(({ id, label, icon: Icon }) => (
            <a
              key={id}
              href={`#/${id}`}
              aria-current={screen === id ? 'page' : undefined}
              className={cn(
                'flex items-center gap-2.5 rounded-lg px-2.5 py-1.5 text-sm transition-colors',
                screen === id
                  ? 'bg-neutral-900 text-white'
                  : 'text-neutral-600 hover:bg-neutral-100 hover:text-neutral-900',
              )}
            >
              <Icon className="size-4" />
              {label}
              {id === 'answers' && <Count value={missing} />}
            </a>
          ))}
        </nav>
        <div className="flex min-h-0 flex-1 flex-col px-3 pb-3">
          <ChatHistory current={chatId} onDeleted={onDeleted} />
        </div>
        <div className="border-t p-2">
          <DropdownMenu>
            <DropdownMenuTrigger className="flex w-full items-center gap-2.5 rounded-lg p-2 text-left hover:bg-neutral-100">
              <div className="flex size-8 items-center justify-center rounded-full bg-neutral-200 text-xs font-semibold">
                {user ? initials(user.name) : 'AD'}
              </div>
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium">{user?.name ?? 'Admin'}</p>
                <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
                  <span
                    className={cn(
                      'size-1.5 rounded-full',
                      mongoUp ? 'bg-emerald-500' : apiUp ? 'bg-amber-500' : 'bg-red-500',
                    )}
                  />
                  {mongoUp ? 'All systems up' : apiUp ? 'Having trouble, please try later' : 'Cannot connect'}
                </p>
              </div>
              <ChevronsUpDown className="size-4 text-muted-foreground" />
            </DropdownMenuTrigger>
            <DropdownMenuContent side="top" align="start" className="w-52">
              {user && <DropdownMenuLabel className="break-all">{user.email}</DropdownMenuLabel>}
              <DropdownMenuLabel className="text-xs font-normal text-muted-foreground">
                {health.data?.app ?? 'Provena AI'}
              </DropdownMenuLabel>
              <DropdownMenuSeparator />
              <DropdownMenuItem onClick={onSignOut}>
                <LogOut /> Sign out
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </aside>

      <div className={cn('flex min-w-0 flex-1 flex-col', screen === 'chat' && 'h-svh')}>
        {/* Small screens: top bar instead of sidebar */}
        <header className="flex items-center justify-between border-b bg-white px-4 py-2 md:hidden">
          <Logo />
          <div className="flex gap-1">
            <button onClick={() => setHistoryOpen(true)} aria-label="Your chats" className="rounded-lg p-2 text-neutral-600">
              <History className="size-4" />
            </button>
            <button
              onClick={onNewChat}
              aria-label="New chat"
              className={cn('rounded-lg p-2', screen === 'chat' ? 'bg-neutral-900 text-white' : 'text-neutral-600')}
            >
              <MessageCircle className="size-4" />
            </button>
            <DropdownMenu>
              <DropdownMenuTrigger
                aria-label="Menu"
                className={cn('rounded-lg p-2', screen === 'chat' ? 'text-neutral-600' : 'bg-neutral-900 text-white')}
              >
                <Menu className="size-4" />
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end" className="w-48">
                {nav.map(({ id, icon: Icon, label }) => (
                  <DropdownMenuItem key={id} asChild>
                    <a href={`#/${id}`} aria-current={screen === id ? 'page' : undefined} className={cn(screen === id && 'font-semibold')}>
                      <Icon /> {label}
                      {id === 'answers' && <Count value={missing} />}
                    </a>
                  </DropdownMenuItem>
                ))}
                <DropdownMenuSeparator />
                <DropdownMenuItem onClick={onSignOut}>
                  <LogOut /> Sign out
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          </div>
        </header>
        {screen === 'chat' ? (
          <main key="chat" className="flex min-h-0 flex-1 animate-in flex-col duration-200 fade-in">{children}</main>
        ) : (
          <main key={screen} className="mx-auto w-full max-w-[1600px] flex-1 animate-in p-4 duration-200 fade-in md:px-6 md:py-5">{children}</main>
        )}
      </div>

      {historyOpen && (
        <div role="dialog" aria-label="Your chats" className="fixed inset-0 z-50 flex flex-col animate-in gap-4 bg-white p-4 duration-200 fade-in md:hidden">
          <div className="flex items-center gap-2">
            <NewChatButton
              active={false}
              onClick={() => {
                setHistoryOpen(false)
                onNewChat()
              }}
            />
            <button onClick={() => setHistoryOpen(false)} aria-label="Close" className="rounded-lg p-2 text-neutral-600">
              <X className="size-4" />
            </button>
          </div>
          <ChatHistory current={chatId} onOpen={() => setHistoryOpen(false)} onDeleted={onDeleted} />
        </div>
      )}
    </div>
  )
}

/** How many questions wait for an answer. */
function Count({ value }: { value: number }) {
  if (value === 0) return null
  return (
    <span className="ml-auto rounded-full bg-amber-100 px-1.5 text-xs font-medium text-amber-800 tabular-nums">
      {value}
      <span className="sr-only"> without an answer</span>
    </span>
  )
}

export function PageHeader({
  title,
  description,
  actions,
}: {
  title: string
  description?: string
  actions?: ReactNode
}) {
  return (
    <div className="mb-5 flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
        {description && <p className="mt-0.5 text-sm text-muted-foreground">{description}</p>}
      </div>
      {actions && <div className="flex items-center gap-2">{actions}</div>}
    </div>
  )
}

/** "Test User" -> "TU" */
function initials(name: string) {
  const words = name.trim().split(/\s+/)
  return [words[0], words.length > 1 ? words[words.length - 1] : ''].map((w) => w.charAt(0)).join('').toUpperCase()
}

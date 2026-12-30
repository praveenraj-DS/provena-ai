import { BookOpen, ChevronsUpDown, Home, LogOut, Network, Users } from 'lucide-react'
import type { ReactNode } from 'react'

import { ChatBubble } from '@/components/ChatBubble'
import { Logo } from '@/components/Logo'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { useHealth } from '@/hooks/queries'
import type { SessionUser } from '@/lib/api'
import { cn } from '@/lib/utils'

export type Screen = 'home' | 'knowledge' | 'graph' | 'leads'

const NAV: { id: Screen; label: string; icon: typeof Home; hint: string }[] = [
  { id: 'home', label: 'Home', icon: Home, hint: 'Overview' },
  { id: 'knowledge', label: 'Knowledge', icon: BookOpen, hint: 'Sources and test chat' },
  { id: 'graph', label: 'Graph', icon: Network, hint: 'Topics and links' },
  { id: 'leads', label: 'Leads', icon: Users, hint: 'Captured contacts' },
]

export function Shell({
  screen,
  graph,
  user,
  onSignOut,
  children,
}: {
  screen: Screen
  /** Whether the Graph screen is set up on this server. */
  graph: boolean
  /** Absent when signed in with the admin key. */
  user?: SessionUser
  onSignOut: () => void
  children: ReactNode
}) {
  const nav = NAV.filter((item) => item.id !== 'graph' || graph)
  const health = useHealth()
  const mongoUp = health.data?.mongo === 'up'
  const apiUp = health.isSuccess

  return (
    <div className="flex min-h-svh bg-neutral-100 text-neutral-900">
      <aside className="sticky top-0 hidden h-svh w-56 shrink-0 flex-col border-r bg-white md:flex">
        <div className="px-5 py-5">
          <Logo />
        </div>
        <nav className="flex-1 space-y-1 px-3">
          <p className="px-2 pb-1 text-[11px] font-medium tracking-wide text-muted-foreground uppercase">
            Workspace
          </p>
          {nav.map(({ id, label, icon: Icon }) => (
            <a
              key={id}
              href={`#/${id}`}
              aria-current={screen === id ? 'page' : undefined}
              className={cn(
                'flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm transition-colors',
                screen === id
                  ? 'bg-neutral-900 text-white'
                  : 'text-neutral-600 hover:bg-neutral-100 hover:text-neutral-900',
              )}
            >
              <Icon className="size-4" />
              {label}
            </a>
          ))}
        </nav>
        <div className="border-t p-3">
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

      <div className="flex min-w-0 flex-1 flex-col">
        {/* Small screens: top bar instead of sidebar */}
        <header className="flex items-center justify-between border-b bg-white px-4 py-3 md:hidden">
          <Logo />
          <div className="flex gap-1">
            {nav.map(({ id, icon: Icon, label }) => (
              <a
                key={id}
                href={`#/${id}`}
                aria-label={label}
                className={cn(
                  'rounded-lg p-2',
                  screen === id ? 'bg-neutral-900 text-white' : 'text-neutral-600',
                )}
              >
                <Icon className="size-4" />
              </a>
            ))}
            <button onClick={onSignOut} aria-label="Sign out" className="rounded-lg p-2 text-neutral-600">
              <LogOut className="size-4" />
            </button>
          </div>
        </header>
        <main className="mx-auto w-full max-w-7xl flex-1 p-4 pb-24 md:p-8 md:pb-24">{children}</main>
      </div>
      <ChatBubble />
    </div>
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
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        {description && <p className="mt-1 text-sm text-muted-foreground">{description}</p>}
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

import { AlertCircle, ArrowLeft, Info, Loader2, ShieldX } from 'lucide-react'
import { useState, type ReactNode } from 'react'

import { Logo } from '@/components/Logo'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'

/** What the login page is showing. */
export type LoginState =
  | { name: 'ready' }
  | { name: 'checking' }
  | { name: 'no-access'; email: string }
  | { name: 'expired' }
  | { name: 'error'; message: string }

/** Google login for the console, shown when the server has it set up. */
export function Login({
  state,
  googleButton,
  adminKeyForm,
  onUseAnotherAccount,
}: {
  state: LoginState
  /** Google draws its own button, so the page only leaves a place for it. */
  googleButton: ReactNode
  /** Backup way in, until Google login is confirmed working. */
  adminKeyForm: ReactNode
  onUseAnotherAccount: () => void
}) {
  const [useKey, setUseKey] = useState(false)

  if (state.name === 'no-access') {
    return (
      <Page
        title="You don't have access"
        description="This Google account isn't on the approved list for this console."
      >
        <div className="flex items-center gap-3 rounded-lg border bg-neutral-50 p-3">
          <ShieldX className="size-5 shrink-0 text-destructive" />
          <div className="min-w-0">
            <p className="text-xs text-muted-foreground">Signed in as</p>
            <p className="text-sm font-medium break-all">{state.email}</p>
          </div>
        </div>
        <Button size="lg" className="w-full" onClick={onUseAnotherAccount}>
          Use another account
        </Button>
        <p className="text-xs text-muted-foreground">
          Need access? Ask the console owner to add your email.
        </p>
      </Page>
    )
  }

  if (useKey) {
    return (
      <Page title="Sign in with the admin key" description="For the owner, if Google sign-in isn't working.">
        {adminKeyForm}
        <Button variant="ghost" className="w-full" onClick={() => setUseKey(false)}>
          <ArrowLeft /> Back to Google sign-in
        </Button>
      </Page>
    )
  }

  const checking = state.name === 'checking'
  return (
    <Page title="Sign in to your console" description="Use the Google account your console owner approved.">
      {state.name === 'expired' && (
        <Notice icon={<Info className="size-4" />}>You were signed out. Please sign in again.</Notice>
      )}
      {state.name === 'error' && (
        <Notice error icon={<AlertCircle className="size-4" />}>
          {state.message}
        </Notice>
      )}
      {checking ? (
        <div role="status" className="flex h-10 items-center justify-center gap-2 text-sm text-muted-foreground">
          <Loader2 className="size-4 animate-spin" /> Signing you in…
        </div>
      ) : (
        googleButton
      )}
      <p className="text-xs text-muted-foreground">
        We only receive your name, email and picture. Your Google password is never shared with us.
      </p>
      {!checking && (
        <div className="border-t pt-3 text-center">
          <Button variant="link" size="sm" className="text-muted-foreground" onClick={() => setUseKey(true)}>
            Use admin key instead
          </Button>
        </div>
      )}
    </Page>
  )
}

function Page({ title, description, children }: { title: string; description: string; children: ReactNode }) {
  return (
    <main className="flex min-h-svh items-center justify-center bg-neutral-100 p-4">
      <Card className="w-full max-w-sm">
        <CardHeader className="gap-3">
          <Logo />
          <div className="space-y-1">
            <CardTitle className="text-xl">
              <h1>{title}</h1>
            </CardTitle>
            <CardDescription className="text-sm">{description}</CardDescription>
          </div>
        </CardHeader>
        <CardContent className="space-y-4">{children}</CardContent>
      </Card>
    </main>
  )
}

function Notice({ icon, error = false, children }: { icon: ReactNode; error?: boolean; children: ReactNode }) {
  return (
    <div
      role={error ? 'alert' : 'status'}
      className={
        'flex items-start gap-2 rounded-lg p-3 text-sm [&>svg]:mt-0.5 [&>svg]:shrink-0 ' +
        (error ? 'bg-destructive/10 text-destructive' : 'bg-neutral-100 text-neutral-700')
      }
    >
      {icon}
      <span>{children}</span>
    </div>
  )
}

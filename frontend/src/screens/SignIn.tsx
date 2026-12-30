import { KeyRound, Loader2 } from 'lucide-react'
import { useState, type FormEvent } from 'react'

import { Logo } from '@/components/Logo'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { adminKey, api } from '@/lib/api'

/** The admin key field and button. `onSubmitKey` throws if the key is refused. */
export function AdminKeyForm({ onSubmitKey }: { onSubmitKey: (key: string) => Promise<void> }) {
  const [key, setKey] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [checking, setChecking] = useState(false)

  async function submit(e: FormEvent) {
    e.preventDefault()
    const value = key.trim()
    if (!value) return
    setChecking(true)
    setError(null)
    try {
      await onSubmitKey(value)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not check the key.')
    } finally {
      setChecking(false)
    }
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      <div className="space-y-2">
        <Label htmlFor="admin-key">Admin key</Label>
        <Input
          id="admin-key"
          type="password"
          autoComplete="current-password"
          autoFocus
          value={key}
          onChange={(e) => setKey(e.target.value)}
          aria-invalid={Boolean(error)}
        />
        {error && <p className="text-sm text-destructive">{error}</p>}
      </div>
      <Button type="submit" className="w-full" disabled={checking || !key.trim()}>
        {checking ? <Loader2 className="animate-spin" /> : <KeyRound />}
        Sign in
      </Button>
      <p className="text-xs text-muted-foreground">
        The key is kept in this browser only. Use Sign out on shared computers.
      </p>
    </form>
  )
}

/** Check the key with the server, then remember it. Throws if it is refused. */
export async function signInWithKey(key: string, onSignedIn: () => void) {
  await api.checkKey(key)
  adminKey.set(key)
  onSignedIn()
}

export function SignIn({ onSignedIn }: { onSignedIn: () => void }) {
  return (
    <div className="flex min-h-svh items-center justify-center bg-neutral-100 p-4">
      <Card className="w-full max-w-sm">
        <CardHeader className="gap-3">
          <Logo />
          <div className="space-y-1">
            <CardTitle className="text-lg">Sign in to your console</CardTitle>
            <CardDescription>
              Enter your server's <code className="text-xs">ADMIN_API_KEY</code>, from its settings (Render:
              Environment tab; locally: the <code className="text-xs">.env</code> file).
            </CardDescription>
          </div>
        </CardHeader>
        <CardContent>
          <AdminKeyForm onSubmitKey={(key) => signInWithKey(key, onSignedIn)} />
        </CardContent>
      </Card>
    </div>
  )
}

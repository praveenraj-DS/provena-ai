import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { toast } from 'sonner'

import { forgetGoogleAccount, GoogleButton } from '@/components/GoogleButton'
import { Shell, type Screen } from '@/components/Shell'
import { adminKey, api, ApiError, UNAUTHORIZED_EVENT, type SessionUser } from '@/lib/api'
import { GraphScreen } from '@/screens/Graph'
import { HomeScreen } from '@/screens/Home'
import { KnowledgeScreen } from '@/screens/Knowledge'
import { LeadsScreen } from '@/screens/Leads'
import { Login, type LoginState } from '@/screens/Login'
import { AdminKeyForm, SignIn, signInWithKey } from '@/screens/SignIn'

const SCREENS: Screen[] = ['home', 'knowledge', 'graph', 'leads']

function screenFromHash(): Screen {
  const name = window.location.hash.replace(/^#\/?/, '') as Screen
  return SCREENS.includes(name) ? name : 'home'
}

/** Signed in with the admin key ("key"), with Google (a user), or not at all. */
type SignedIn = 'key' | SessionUser | null

export default function App() {
  const queryClient = useQueryClient()
  const [signedIn, setSignedIn] = useState<SignedIn>(() => (adminKey.get() ? 'key' : null))
  // undefined: still asking the server; null: only the admin key can be used.
  const [clientId, setClientId] = useState<string | null | undefined>(undefined)
  // undefined: still asking the server.
  const [graph, setGraph] = useState<boolean | undefined>(undefined)
  const [login, setLogin] = useState<LoginState>({ name: 'ready' })
  const [screen, setScreen] = useState<Screen>(screenFromHash)

  useEffect(() => {
    api.session().then(
      ({ google_client_id, user, graph }) => {
        setGraph(graph)
        setClientId(google_client_id)
        if (user) setSignedIn((current) => current ?? user)
      },
      () => {
        setGraph(false)
        setClientId(null)
      },
    )
  }, [])

  useEffect(() => {
    const onHash = () => setScreen(screenFromHash())
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])

  useEffect(() => {
    // Any admin call answered 401 means the key or session is no longer valid.
    const onUnauthorized = () => {
      const hadKey = Boolean(adminKey.get())
      adminKey.clear()
      queryClient.clear()
      setSignedIn(null)
      setLogin({ name: 'expired' })
      if (hadKey) toast.error('Your admin key was rejected. Please sign in again.')
    }
    window.addEventListener(UNAUTHORIZED_EVENT, onUnauthorized)
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, onUnauthorized)
  }, [queryClient])

  if (!signedIn) {
    if (clientId === undefined) return <div className="min-h-svh bg-neutral-100" />

    const signedInWithKey = () => setSignedIn('key')
    if (clientId === null) return <SignIn onSignedIn={signedInWithKey} />

    const signInWithGoogle = async (credential: string) => {
      setLogin({ name: 'checking' })
      try {
        const user = await api.googleSignIn(credential)
        setSignedIn(user)
        setLogin({ name: 'ready' })
      } catch (err) {
        if (err instanceof ApiError && err.code === 'no_access') {
          setLogin({ name: 'no-access', email: String(err.details.email ?? '') })
        } else {
          setLogin({ name: 'error', message: err instanceof Error ? err.message : 'Could not sign you in.' })
        }
      }
    }
    return (
      <Login
        state={login}
        googleButton={
          <GoogleButton
            clientId={clientId}
            onCredential={signInWithGoogle}
            onLoadError={() =>
              setLogin({ name: 'error', message: "Couldn't reach Google. Check your connection and reload the page." })
            }
          />
        }
        adminKeyForm={<AdminKeyForm onSubmitKey={(key) => signInWithKey(key, signedInWithKey)} />}
        onUseAnotherAccount={() => {
          forgetGoogleAccount()
          setLogin({ name: 'ready' })
        }}
      />
    )
  }

  const signOut = async () => {
    try {
      // Also with the admin key: a Google session may exist beside it.
      await api.signOut()
    } catch {
      // Without the server the cookie stays, so this person is still signed in.
      if (signedIn !== 'key') {
        toast.error('Could not sign out. Please try again.')
        return
      }
    }
    adminKey.clear()
    forgetGoogleAccount()
    queryClient.clear()
    setLogin({ name: 'ready' })
    setSignedIn(null)
  }

  // An old link or bookmark to a screen that is switched off opens Home.
  const shown = screen === 'graph' && graph === false ? 'home' : screen

  return (
    <Shell screen={shown} graph={graph === true} user={signedIn === 'key' ? undefined : signedIn} onSignOut={signOut}>
      {shown === 'home' && <HomeScreen />}
      {shown === 'knowledge' && <KnowledgeScreen />}
      {shown === 'graph' && graph && <GraphScreen />}
      {shown === 'leads' && <LeadsScreen />}
    </Shell>
  )
}

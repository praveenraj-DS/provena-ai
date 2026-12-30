import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { toast } from 'sonner'

import { forgetGoogleAccount, GoogleButton } from '@/components/GoogleButton'
import { Shell, type Screen } from '@/components/Shell'
import { adminKey, api, ApiError, UNAUTHORIZED_EVENT, type SessionUser } from '@/lib/api'
import { AnswersScreen } from '@/screens/Answers'
import { ChatScreen } from '@/screens/Chat'
import { GraphScreen } from '@/screens/Graph'
import { HomeScreen } from '@/screens/Home'
import { KnowledgeScreen } from '@/screens/Knowledge'
import { LeadsScreen } from '@/screens/Leads'
import { Login, type LoginState } from '@/screens/Login'
import { SettingsScreen } from '@/screens/Settings'
import { AdminKeyForm, SignIn, signInWithKey } from '@/screens/SignIn'

const SCREENS: Screen[] = ['chat', 'home', 'knowledge', 'answers', 'graph', 'leads', 'settings']

interface Route {
  screen: Screen
  /** From "#/chat/<id>". */
  chatId: string | null
  /** From "#/chat/about:<source>". */
  about: string | null
  /** A new number each time a page is opened, so opening a chat always starts it afresh. */
  visit: number
}

let visits = 0

const ABOUT = 'about:'

function routeFromHash(): Route {
  const [name, id] = window.location.hash.replace(/^#\/?/, '').split('/')
  const screen = SCREENS.includes(name as Screen) ? (name as Screen) : 'home'
  // "#/chat/about:<source>": a new chat that searches only that document.
  const about = screen === 'chat' && id?.startsWith(ABOUT) ? decodeURIComponent(id.slice(ABOUT.length)) : null
  return { screen, chatId: screen === 'chat' && id && !about ? id : null, about, visit: ++visits }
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
  const [route, setRoute] = useState(routeFromHash)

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
    const onHash = () => setRoute(routeFromHash())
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
    if (clientId === undefined) return <div className="min-h-svh page-shade" />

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
  const shown = route.screen === 'graph' && graph === false ? 'home' : route.screen
  const user = signedIn === 'key' ? undefined : signedIn

  const newChat = () => {
    // Without a change of address there is no event: start afresh by hand.
    if (window.location.hash === '#/chat') setRoute(routeFromHash())
    else window.location.hash = '#/chat'
  }

  return (
    <Shell
      screen={shown}
      chatId={route.chatId}
      onNewChat={newChat}
      graph={graph === true}
      user={user}
      onSignOut={signOut}
    >
      {shown === 'chat' && (
        <ChatScreen
          key={route.visit}
          chatId={route.chatId}
          about={route.about}
          graph={graph === true}
          name={user?.name}
          onSaved={(id) => {
            // The same page, now with an address of its own: not a new visit.
            window.history.replaceState(null, '', `#/chat/${id}`)
            setRoute((r) => ({ ...r, chatId: id }))
          }}
        />
      )}
      {shown === 'home' && <HomeScreen />}
      {shown === 'knowledge' && <KnowledgeScreen />}
      {shown === 'graph' && graph && <GraphScreen />}
      {shown === 'answers' && <AnswersScreen />}
      {shown === 'leads' && <LeadsScreen />}
      {shown === 'settings' && <SettingsScreen />}
    </Shell>
  )
}

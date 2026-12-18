import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { toast } from 'sonner'

import { Shell, type Screen } from '@/components/Shell'
import { adminKey, UNAUTHORIZED_EVENT } from '@/lib/api'
import { HomeScreen } from '@/screens/Home'
import { KnowledgeScreen } from '@/screens/Knowledge'
import { LeadsScreen } from '@/screens/Leads'
import { SignIn } from '@/screens/SignIn'

const SCREENS: Screen[] = ['home', 'knowledge', 'leads']

function screenFromHash(): Screen {
  const name = window.location.hash.replace(/^#\/?/, '') as Screen
  return SCREENS.includes(name) ? name : 'home'
}

export default function App() {
  const queryClient = useQueryClient()
  const [signedIn, setSignedIn] = useState(() => Boolean(adminKey.get()))
  const [screen, setScreen] = useState<Screen>(screenFromHash)

  useEffect(() => {
    const onHash = () => setScreen(screenFromHash())
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])

  useEffect(() => {
    // Any admin call answered 401 means the stored key is no longer valid.
    const onUnauthorized = () => {
      adminKey.clear()
      queryClient.clear()
      setSignedIn(false)
      toast.error('Your admin key was rejected. Please sign in again.')
    }
    window.addEventListener(UNAUTHORIZED_EVENT, onUnauthorized)
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, onUnauthorized)
  }, [queryClient])

  if (!signedIn) return <SignIn onSignedIn={() => setSignedIn(true)} />

  const signOut = () => {
    adminKey.clear()
    queryClient.clear()
    setSignedIn(false)
  }

  return (
    <Shell screen={screen} onSignOut={signOut}>
      {screen === 'home' && <HomeScreen />}
      {screen === 'knowledge' && <KnowledgeScreen />}
      {screen === 'leads' && <LeadsScreen />}
    </Shell>
  )
}

// Development only: shows every login screen with made-up data at
// http://localhost:5173/#/login-preview. Left out of the production build.
import { useState } from 'react'

import { PageHeader, Shell } from '@/components/Shell'
import { Button } from '@/components/ui/button'
import { Login, type LoginState } from '@/screens/Login'
import { AdminKeyForm } from '@/screens/SignIn'

const STATES: { label: string; state: LoginState | 'signed-in' }[] = [
  { label: 'Sign in', state: { name: 'ready' } },
  { label: 'Signing in', state: { name: 'checking' } },
  { label: 'No access', state: { name: 'no-access', email: 'someone@example.com' } },
  { label: 'Signed out', state: { name: 'expired' } },
  { label: 'Error', state: { name: 'error', message: "Couldn't reach Google. Check your connection and try again." } },
  { label: 'Signed in', state: 'signed-in' },
]

export function LoginPreview() {
  const [index, setIndex] = useState(0)
  const { state } = STATES[index]
  return (
    <>
      {state === 'signed-in' ? (
        <Shell
          screen="home"
          chatId={null}
          onNewChat={() => {}}
          graph
          user={{ name: 'Test User', email: 'tester1@example.com' }}
          onSignOut={() => setIndex(0)}
        >
          <PageHeader title="Home" description="The console opens here. Your account is at the bottom left." />
        </Shell>
      ) : (
        <Login
          key={index}
          state={state}
          googleButton={<SampleGoogleButton onClick={() => setIndex(1)} />}
          adminKeyForm={<AdminKeyForm onSubmitKey={async () => setIndex(5)} />}
          onUseAnotherAccount={() => setIndex(0)}
        />
      )}
      <div className="fixed bottom-4 left-1/2 z-50 flex w-max max-w-[calc(100vw-9rem)] -translate-x-1/2 flex-wrap justify-center gap-1 rounded-xl border bg-white p-1.5 shadow-md">
        {STATES.map(({ label }, i) => (
          <Button key={label} size="sm" variant={i === index ? 'default' : 'ghost'} onClick={() => setIndex(i)}>
            {label}
          </Button>
        ))}
      </div>
    </>
  )
}

/** Stand-in for the button Google's own script will draw. */
function SampleGoogleButton({ onClick }: { onClick: () => void }) {
  return (
    <Button variant="outline" className="h-10 w-full gap-3" onClick={onClick}>
      <svg viewBox="0 0 48 48" aria-hidden="true" className="size-[18px]">
        <path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z" />
        <path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z" />
        <path fill="#FBBC05" d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z" />
        <path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z" />
      </svg>
      Sign in with Google
    </Button>
  )
}

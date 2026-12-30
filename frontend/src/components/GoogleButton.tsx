import { useEffect, useRef } from 'react'

// Google's own sign-in script. It must be loaded from Google, and it draws
// the button itself: https://developers.google.com/identity/gsi/web
const SCRIPT = 'https://accounts.google.com/gsi/client'

interface GoogleId {
  initialize(options: { client_id: string; callback: (r: { credential: string }) => void }): void
  renderButton(parent: HTMLElement, options: Record<string, string | number>): void
  disableAutoSelect(): void
}

const googleId = () =>
  (window as { google?: { accounts?: { id?: GoogleId } } }).google?.accounts?.id

let loading: Promise<GoogleId> | null = null

function loadGoogle(): Promise<GoogleId> {
  loading ??= new Promise<GoogleId>((resolve, reject) => {
    const script = document.createElement('script')
    script.src = SCRIPT
    script.async = true
    script.onload = () => {
      const id = googleId()
      if (id) resolve(id)
      else reject(new Error('Google script did not start'))
    }
    script.onerror = () => reject(new Error('Google script did not load'))
    document.head.append(script)
  }).catch((err) => {
    loading = null // allow another try
    throw err
  })
  return loading
}

/** Ask again which account to use, instead of picking the last one. */
export const forgetGoogleAccount = () => googleId()?.disableAutoSelect()

export function GoogleButton({
  clientId,
  onCredential,
  onLoadError,
}: {
  clientId: string
  onCredential: (credential: string) => void
  onLoadError: () => void
}) {
  const holder = useRef<HTMLDivElement>(null)
  const handlers = useRef({ onCredential, onLoadError })
  useEffect(() => {
    handlers.current = { onCredential, onLoadError }
  })

  useEffect(() => {
    let gone = false
    loadGoogle().then(
      (id) => {
        if (gone || !holder.current) return
        id.initialize({
          client_id: clientId,
          callback: (r) => handlers.current.onCredential(r.credential),
        })
        holder.current.replaceChildren()
        id.renderButton(holder.current, {
          theme: 'outline',
          size: 'large',
          text: 'signin_with',
          logo_alignment: 'center',
          width: Math.min(400, holder.current.clientWidth),
        })
      },
      () => {
        if (!gone) handlers.current.onLoadError()
      },
    )
    return () => {
      gone = true
    }
  }, [clientId])

  return <div ref={holder} className="flex min-h-10 justify-center" />
}

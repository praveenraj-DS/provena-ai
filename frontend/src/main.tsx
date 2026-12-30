import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { lazy, StrictMode, Suspense } from 'react'
import { createRoot } from 'react-dom/client'

import App from '@/App'
import { Toaster } from '@/components/ui/sonner'
import { TooltipProvider } from '@/components/ui/tooltip'
import { ApiError } from '@/lib/api'
import './index.css'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 10_000,
      // Don't retry auth or validation errors; retry network/5xx once.
      retry: (count, error) =>
        count < 1 && !(error instanceof ApiError && error.status >= 400 && error.status < 500),
    },
  },
})

// Design preview of the Google login screens; `import.meta.env.DEV` is false in
// the production build, so neither the page nor its code is shipped.
const LoginPreview = import.meta.env.DEV
  ? lazy(() => import('@/screens/LoginPreview').then((m) => ({ default: m.LoginPreview })))
  : null
const showPreview = LoginPreview && window.location.hash === '#/login-preview'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <TooltipProvider>
        {showPreview ? (
          <Suspense>
            <LoginPreview />
          </Suspense>
        ) : (
          <App />
        )}
        <Toaster position="top-center" richColors />
      </TooltipProvider>
    </QueryClientProvider>
  </StrictMode>,
)

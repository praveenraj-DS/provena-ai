import { toast } from 'sonner'

import { useUpload } from '@/hooks/queries'
import type { Source } from '@/lib/api'

export const ACCEPT = '.pdf,.docx,.xlsx,.pptx,.csv,.txt,.md,.png,.jpg,.jpeg,.webp'
export const MAX_MB = 10

/** Sends chosen files to the server. onAdded: one was received and is being read. */
export function useUploadFiles(onAdded?: (source: Source) => void) {
  const upload = useUpload()
  const send = (files: FileList | null) => {
    for (const file of Array.from(files ?? [])) {
      if (file.size > MAX_MB * 1024 * 1024) toast.error(`${file.name} is larger than ${MAX_MB} MB.`)
      // A failed upload already shows its reason.
      else upload.mutateAsync(file).then(onAdded, () => {})
    }
  }
  return { send, isPending: upload.isPending }
}

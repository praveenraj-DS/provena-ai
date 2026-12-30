import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'

import { api, ApiError } from '@/lib/api'

export const keys = {
  sources: ['sources'] as const,
  leads: (minScore: number) => ['leads', minScore] as const,
  starters: ['starters'] as const,
  chats: ['chats'] as const,
  answers: ['answers'] as const,
  assistant: ['assistant'] as const,
  health: ['health'] as const,
  usage: ['usage'] as const,
  graph: ['graph'] as const, // every graph query starts with this
  graphSources: ['graph', 'sources'] as const,
}

export function useSources() {
  return useQuery({
    queryKey: keys.sources,
    queryFn: api.listSources,
    // While anything is processing, check every 2 s until it settles.
    refetchInterval: (query) =>
      query.state.data?.some((s) => s.status === 'processing') ? 2000 : false,
  })
}

export function useLeads(minScore = 0) {
  return useQuery({ queryKey: keys.leads(minScore), queryFn: () => api.listLeads(minScore) })
}

export function useSendLead() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: api.sendLead,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['leads'] }),
  })
}

export function useUsage() {
  return useQuery({ queryKey: keys.usage, queryFn: api.usage })
}

export function useHealth() {
  return useQuery({ queryKey: keys.health, queryFn: api.health, refetchInterval: 30000 })
}

export function useStarters() {
  return useQuery({ queryKey: keys.starters, queryFn: api.starters, staleTime: Infinity })
}

export function useChats() {
  return useQuery({ queryKey: keys.chats, queryFn: api.listChats })
}

/** A saved chat, read once when it is opened. */
export function useSavedChat(id: string | null) {
  return useQuery({
    queryKey: ['chat', id],
    queryFn: () => api.readChat(id!),
    enabled: id !== null,
    gcTime: 0, // it grows while in use, so never open an old copy
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
  })
}

export function useDeleteChat() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: api.deleteChat,
    onSettled: () => qc.invalidateQueries({ queryKey: keys.chats }),
    onError,
  })
}

export function useAnswers() {
  return useQuery({ queryKey: keys.answers, queryFn: api.answers })
}

export function useSaveAnswer() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: api.saveAnswer,
    onSuccess: () => {
      toast.success('Saved. The chat can use it in a few seconds.')
      return qc.invalidateQueries({ queryKey: keys.answers })
    },
    onError,
  })
}

export function useDeleteAnswer() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: api.deleteAnswer,
    onSettled: () => qc.invalidateQueries({ queryKey: keys.answers }),
    onError,
  })
}

export function useDismissQuestion() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: api.dismissQuestion,
    onSettled: () => qc.invalidateQueries({ queryKey: keys.answers }),
    onError,
  })
}

export function useAssistant() {
  // Not read again while the form is open, or it would compare with someone's half-typed text.
  return useQuery({ queryKey: keys.assistant, queryFn: api.assistant, refetchOnWindowFocus: false })
}

export function useSaveAssistant() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: api.saveAssistant,
    onSuccess: (saved) => {
      toast.success('Settings saved')
      qc.setQueryData(keys.assistant, saved)
      qc.invalidateQueries({ queryKey: keys.starters })
    },
    onError,
  })
}

/** The topics behind one answer. Uses no AI request. */
export function useAnswerGraph(passages: string[], answer: string) {
  return useQuery({
    queryKey: [...keys.graph, 'answer', passages, answer],
    queryFn: () => api.answerGraph(passages, answer),
    staleTime: Infinity, // only changes after a build, which refreshes it
  })
}

export function useGraphSources() {
  return useQuery({
    queryKey: keys.graphSources,
    queryFn: api.graphSources,
    // While one is being built, follow its progress.
    refetchInterval: (query) =>
      query.state.data?.sources.some((s) => s.status === 'building' || s.status === 'waiting') ? 3000 : false,
  })
}

export function useGraph(sourceId: string | null) {
  return useQuery({
    queryKey: [...keys.graph, 'read', sourceId],
    queryFn: () => api.graph(sourceId),
    // New data would shuffle the drawing; it only changes after a build.
    refetchOnWindowFocus: false,
  })
}

export function usePassages(topic: string, other: string | null, sourceId: string | null) {
  return useQuery({
    queryKey: [...keys.graph, 'passages', topic, other, sourceId],
    queryFn: () => api.passages(topic, other, sourceId),
  })
}

export function useBuildGraph() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: api.buildGraph,
    onSuccess: (overview) => qc.setQueryData(keys.graphSources, overview),
    onError,
  })
}

function onError(error: Error) {
  toast.error(error.message)
}

export function useUpload() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: api.uploadSource,
    onSuccess: (source) => {
      toast.success(`Processing ${source.doc_name}`)
      qc.invalidateQueries({ queryKey: keys.sources })
    },
    onError,
  })
}

export function useAddUrl() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: api.addUrl,
    onSuccess: () => {
      toast.success('Fetching page')
      qc.invalidateQueries({ queryKey: keys.sources })
    },
    onError,
  })
}

export function useFindPages() {
  return useMutation({ mutationFn: api.findPages, onError })
}

export function useAddUrls() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: api.addUrls,
    onSuccess: (added) => {
      toast.success(added.length === 1 ? 'Reading 1 page' : `Reading ${added.length} pages`)
      qc.invalidateQueries({ queryKey: keys.sources })
    },
    onError,
  })
}

/** Delete all pages of a website, a few at a time. `onProgress`: how many are done. */
export function useDeleteSources(onProgress: (done: number) => void) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (ids: string[]) => {
      const waiting = [...ids]
      let done = 0
      async function worker() {
        for (let id = waiting.shift(); id; id = waiting.shift()) {
          try {
            await api.deleteSource(id)
          } catch (err) {
            // Already gone is fine; anything else stops the rest.
            if (!(err instanceof ApiError && err.status === 404)) {
              waiting.length = 0
              throw err
            }
          }
          onProgress(++done)
        }
      }
      await Promise.all(Array.from({ length: 4 }, worker))
    },
    onSuccess: () => toast.success('Website deleted'),
    onSettled: () => {
      qc.invalidateQueries({ queryKey: keys.graph })
      qc.invalidateQueries({ queryKey: keys.sources })
    },
    onError,
  })
}

export function useDeleteSource() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: api.deleteSource,
    onSuccess: () => {
      toast.success('Source deleted')
      qc.invalidateQueries({ queryKey: keys.graph })
      qc.invalidateQueries({ queryKey: keys.sources })
    },
    onError,
  })
}

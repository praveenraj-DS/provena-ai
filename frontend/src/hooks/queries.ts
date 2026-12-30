import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'

import { api } from '@/lib/api'

export const keys = {
  sources: ['sources'] as const,
  leads: (minScore: number) => ['leads', minScore] as const,
  starters: ['starters'] as const,
  health: ['health'] as const,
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

export function useHealth() {
  return useQuery({ queryKey: keys.health, queryFn: api.health, refetchInterval: 30000 })
}

export function useStarters() {
  return useQuery({ queryKey: keys.starters, queryFn: api.starters, staleTime: Infinity })
}

export function useGraphSources() {
  return useQuery({
    queryKey: keys.graphSources,
    queryFn: api.graphSources,
    // While one is being built, follow its progress.
    refetchInterval: (query) =>
      query.state.data?.sources.some((s) => s.status === 'building') ? 3000 : false,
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

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'

import { api } from '@/lib/api'

export const keys = {
  sources: ['sources'] as const,
  leads: (minScore: number) => ['leads', minScore] as const,
  health: ['health'] as const,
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

export function useHealth() {
  return useQuery({ queryKey: keys.health, queryFn: api.health, refetchInterval: 30000 })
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
      qc.invalidateQueries({ queryKey: keys.sources })
    },
    onError,
  })
}

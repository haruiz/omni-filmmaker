"use client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { combineVideos, clearRetry, createVideo, decideReview, getProduction, getReview, getTimeline, regenerateChunk, retryVideo, saveChunkScript } from "../services/production";
import { needsPolling, mergeProduction, type Production } from "../models/production";
export const productionKeys = { all: ["production"] as const, project: (id: string) => ["production", id] as const, review: (id: string, attempt: string) => ["production", id, attempt, "review"] as const };
export function useProduction(id: string, initial?: Production) { return useQuery({ initialData: initial, queryKey: productionKeys.project(id), structuralSharing: mergeProduction, queryFn: ({ signal }) => getProduction(id, signal), refetchInterval: q => needsPolling(q.state.data) ? 2000 : false, refetchOnWindowFocus: true, refetchOnReconnect: true, retry: false }); }
export function useReview(id: string, attempt: string, enabled: boolean) { return useQuery({ queryKey: productionKeys.review(id, attempt), queryFn: ({ signal }) => getReview(id, attempt, signal), enabled }); }
function useRefreshProduction() { const client = useQueryClient(); return async () => { await Promise.all([client.invalidateQueries({ queryKey: productionKeys.all }), client.invalidateQueries({ queryKey: ["projects"] })]); }; }
export function useCreateVideo() { const refresh = useRefreshProduction(); return useMutation({ mutationFn: ({ id, key }: { id: string; key: string }) => createVideo(id, key), onSuccess: refresh, retry: false }); }
export function useRetryVideo() { const refresh = useRefreshProduction(); return useMutation({ mutationFn: ({ id, attempt, key, acknowledgeDuplicateRisk = false }: { id: string; attempt: string; key: string; acknowledgeDuplicateRisk?: boolean }) => retryVideo(id, attempt, key, acknowledgeDuplicateRisk), onSuccess: refresh, retry: false }); }
export function useReviewDecision() { const refresh = useRefreshProduction(); return useMutation({ mutationFn: (args: Parameters<typeof decideReview>) => decideReview(...args), onSuccess: refresh, retry: false }); }

export function useTimeline(id: string, attempt?: string) {
  return useQuery({ queryKey: ["production", id, attempt, "timeline"], queryFn: ({ signal }) => getTimeline(id, attempt!, signal),
    enabled: Boolean(attempt), retry: false,
    // Follow a clip through regeneration without the owner refreshing.
    refetchInterval: query => query.state.data?.chunks.some(chunk => chunk.status !== "ready") ? 4000 : false });
}

/** Save an edited clip script into the existing timeline cache. */
export function useSaveChunkScript(id: string, attempt: string) {
  const client = useQueryClient();
  return useMutation({ retry: false,
    mutationFn: ({ chunk, script }: { chunk: string; script: Record<string, unknown> }) => saveChunkScript(id, attempt, chunk, script),
    onSuccess: value => client.setQueryData(["production", id, attempt, "timeline"], value) });
}

/** Request one clip's replacement generation; the response starts the polling. */
export function useRegenerateChunk(id: string, attempt: string) {
  const client = useQueryClient();
  return useMutation({ retry: false,
    mutationFn: ({ chunk, aspectRatio, instruction = "" }: { chunk: string; aspectRatio: string; instruction?: string }) =>
      regenerateChunk(id, attempt, chunk, crypto.randomUUID(), aspectRatio, instruction),
    onSuccess: value => client.setQueryData(["production", id, attempt, "timeline"], value) });
}

/** Publish the combined movie into the existing timeline cache. */
export function useCombineVideos(id: string, attempt: string) {
  const client = useQueryClient();
  return useMutation({ mutationFn: () => combineVideos(id, attempt), retry: false,
    onSuccess: value => client.setQueryData(["production", id, attempt, "timeline"], value) });
}

/** Refresh project and production state after clearing a failed attempt. */
export function useClearRetry() {
  const refresh=useRefreshProduction(),client=useQueryClient();
  return useMutation({mutationFn:({id,attempt}:{id:string;attempt:string})=>clearRetry(id,attempt),retry:false,onSuccess:async(value,args)=>{client.setQueryData(productionKeys.project(args.id),value);await refresh();}});
}

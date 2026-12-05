import { reviewCommand } from "../forms/screenplay-review/mappers";
import { requestJson } from "@/lib/http/client";
import { productionSchema, reviewSchema } from "../models/production";
import type { ReviewFormValues } from "../forms/screenplay-review/schema";
const base = (id: string) => `/api/projects/${encodeURIComponent(id)}`;
export async function getProduction(id: string, signal?: AbortSignal) { return productionSchema.parse(await requestJson(`${base(id)}/production`, { signal })); }
export async function getReview(id: string, attempt: string, signal?: AbortSignal) { return reviewSchema.parse(await requestJson(`${base(id)}/productions/${attempt}/review`, { signal })); }
export async function createVideo(id: string, key: string) { return productionSchema.parse(await requestJson(`${base(id)}/productions`, { method: "POST", headers: { "Idempotency-Key": key }, body: "{}" })); }
export async function retryVideo(id: string, attempt: string, key: string, acknowledgeDuplicateRisk = false) { return requestJson(`${base(id)}/productions/${attempt}/retry`, { method: "POST", headers: { "Idempotency-Key": key }, body: JSON.stringify({ acknowledge_duplicate_risk: acknowledgeDuplicateRisk }) }); }
export async function decideReview(id: string, attempt: string, review: string, version: number, values: ReviewFormValues, key: string) { return requestJson(`${base(id)}/productions/${attempt}/review`, { method: "POST", headers: { "Idempotency-Key": key }, body: JSON.stringify(reviewCommand(review, version, values)) }); }

/** Fetch the validated immutable Ready manifest. */
export async function getTimeline(projectId: string, attemptId: string, signal?: AbortSignal) {
  const { timelineSchema } = await import("../models/timeline");
  return timelineSchema.parse(await requestJson(`/api/projects/${projectId}/productions/${attemptId}/timeline`, { signal }));
}

/** Clear the failed selection while retaining its history and artifacts. */
export async function clearRetry(id: string, attempt: string) {
  return productionSchema.parse(await requestJson(`${base(id)}/productions/${attempt}/clear`, {method:"POST",body:"{}"}));
}

/** Combine saved clips without submitting another generation request. */
export async function combineVideos(id: string, attempt: string) {
  const { timelineSchema } = await import("../models/timeline");
  return timelineSchema.parse(await requestJson(`${base(id)}/productions/${attempt}/combine`, { method: "POST", body: "{}" }));
}

/** Save an owner-edited clip script; no generation is requested. */
export async function saveChunkScript(id: string, attempt: string, chunk: string, script: Record<string, unknown>) {
  const { timelineSchema } = await import("../models/timeline");
  return timelineSchema.parse(await requestJson(`${base(id)}/productions/${attempt}/chunks/${chunk}/script`,
    { method: "PUT", body: JSON.stringify(script) }));
}

/** Request one paid replacement generation for a single clip. */
export async function regenerateChunk(id: string, attempt: string, chunk: string, key: string, aspectRatio: string, instruction = "") {
  const { timelineSchema } = await import("../models/timeline");
  return timelineSchema.parse(await requestJson(`${base(id)}/productions/${attempt}/chunks/${chunk}/regenerate`,
    { method: "POST", body: JSON.stringify({ aspect_ratio: aspectRatio, instruction }), headers: { "Idempotency-Key": key } }));
}

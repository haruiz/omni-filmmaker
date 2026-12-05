import { z } from "zod";
const timestamp = z.string().datetime({ offset: true });
export const attemptSchema = z.object({
  attempt_id: z.string().uuid(), project_id: z.string().uuid(),
  status: z.enum(["queued", "processing", "needs_approval", "ready", "failed"]),
  stage: z.string().nullable(), version: z.number().int().positive(),
  created_at: timestamp, updated_at: timestamp, started_at: timestamp.nullable(), finished_at: timestamp.nullable(),
  completed_chunks: z.number().int().nonnegative(), total_chunks: z.number().int().nonnegative().nullable(),
  retry_allowed: z.boolean(), outcome_unresolved: z.boolean(), reconciliation_status: z.enum(["none", "pending", "resolved"]),
  error: z.object({ code: z.string(), message: z.string(), stage: z.string().nullable() }).nullable().optional(),
  fallbacks: z.array(z.object({ id: z.string(), chunk_id: z.string(), chunk_sequence: z.number().int().positive(), original_generation_path: z.string(), fallback_generation_path: z.string(), reason: z.string() })).default([]),
}).superRefine((v, ctx) => {
  const created = Date.parse(v.created_at), updated = Date.parse(v.updated_at);
  const started = v.started_at === null ? null : Date.parse(v.started_at), finished = v.finished_at === null ? null : Date.parse(v.finished_at);
  if (["failed", "ready"].includes(v.status) !== (finished !== null) || updated < created ||
      (started !== null && started < created) || (finished !== null && (finished < created || (started !== null && finished < started))))
    ctx.addIssue({ code: "custom", message: "Invalid production timestamps" });
  if (v.total_chunks !== null && v.completed_chunks > v.total_chunks)
    ctx.addIssue({ code: "custom", message: "Invalid chunk progress" });
  if ((v.outcome_unresolved && (v.status !== "failed" || v.reconciliation_status !== "pending" || v.retry_allowed)) ||
      (v.retry_allowed && (v.status !== "failed" || v.reconciliation_status !== "resolved" || v.outcome_unresolved)))
    ctx.addIssue({ code: "custom", message: "Invalid retry eligibility" });
});
export const productionSchema = z.union([z.object({ status: z.literal("not_started"), attempt_id: z.null() }), attemptSchema]);
export type Production = z.infer<typeof productionSchema>;
export type Attempt = z.infer<typeof attemptSchema>;
export const reviewSchema = z.object({ id: z.string().uuid(), attempt_id: z.string().uuid(), version: z.number().int().positive(), screenplay: z.string(), decision: z.enum(["pending", "approved", "revise"]) });
export type Review = z.infer<typeof reviewSchema>;
export function needsPolling(value?: Production): boolean { return !!value && value.status !== "not_started" && (["queued", "processing", "needs_approval"].includes(value.status) || value.reconciliation_status === "pending"); }

/** Reject an older response for the same persisted attempt without hiding a new successor. */
export function mergeProduction(previous: unknown, incoming: unknown): Production {
  const next = productionSchema.parse(incoming), old = productionSchema.safeParse(previous);
  if (old.success && old.data.status !== "not_started" && next.status !== "not_started" &&
      old.data.attempt_id === next.attempt_id && old.data.version > next.version) return old.data;
  return next;
}

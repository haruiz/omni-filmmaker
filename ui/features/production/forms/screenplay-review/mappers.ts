import type { ReviewFormValues } from "./types";
/** Map validated form intent without emitting irrelevant approval feedback. */
export function reviewCommand(reviewId: string, version: number, values: ReviewFormValues) {
  return { review_id: reviewId, version, decision: values.decision,
    ...(values.decision === "revise" ? { feedback: values.feedback } : {}) };
}

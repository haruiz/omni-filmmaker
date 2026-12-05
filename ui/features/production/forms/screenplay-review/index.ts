"use client";
import { defaultValues } from "./defaultValues";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { reviewFormSchema, type ReviewFormValues } from "./schema";
import { useReviewDecision } from "../../queries/production";
import type { Review } from "../../models/production";
export function useScreenplayReviewForm(project: string, review: Review, onComplete: () => void) {
  const [keys] = useState(() => new Map<string, string>()), mutation = useReviewDecision();
  const form = useForm<ReviewFormValues>({ resolver: zodResolver(reviewFormSchema), defaultValues, mode: "onTouched", reValidateMode: "onChange" });
  const submit = form.handleSubmit(async values => { const intent = JSON.stringify(values); if (!keys.has(intent)) keys.set(intent, crypto.randomUUID()); try { await mutation.mutateAsync([project, review.attempt_id, review.id, review.version, values, keys.get(intent)!]); onComplete(); } catch { /* Render the persisted mutation error without closing review. */ } });
  return { form, submit, mutation };
}

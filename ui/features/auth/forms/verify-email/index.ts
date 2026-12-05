"use client";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { useVerifyEmailMutation } from "../../queries/accounts";
import { verifyEmailSchema } from "./schema";
import type { VerifyEmailValues } from "./types";
import { defaultValues } from "./defaultValues";
import { toPayload } from "./mappers";
export function useVerifyEmailForm(initial: Partial<VerifyEmailValues> = {}) {
  const mutation = useVerifyEmailMutation();
  const form = useForm<VerifyEmailValues>({ resolver: zodResolver(verifyEmailSchema), defaultValues: { ...defaultValues, ...initial } });
  const submit = form.handleSubmit(async (values) => {
    try { await mutation.mutateAsync(toPayload(values));  } catch { /* Mutation state renders the error. */ }
  });
  return { form, submit, pending: mutation.isPending, error: mutation.error?.message, success: mutation.isSuccess };
}

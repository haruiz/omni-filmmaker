"use client";
import { useRouter } from "next/navigation";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { useLoginMutation } from "../../queries/accounts";
import { loginSchema } from "./schema";
import type { LoginValues } from "./types";
import { defaultValues } from "./defaultValues";
import { toPayload } from "./mappers";
export function useLoginForm(initial: Partial<LoginValues> = {}) {
  const router = useRouter();
  const mutation = useLoginMutation();
  const form = useForm<LoginValues>({ resolver: zodResolver(loginSchema), defaultValues: { ...defaultValues, ...initial } });
  const submit = form.handleSubmit(async (values) => {
    try { await mutation.mutateAsync(toPayload(values)); router.replace("/projects"); router.refresh(); } catch { /* Mutation state renders the error. */ }
  });
  return { form, submit, pending: mutation.isPending, error: mutation.error?.message, success: mutation.isSuccess };
}

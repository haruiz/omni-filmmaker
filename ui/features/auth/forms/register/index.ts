"use client";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { useRegisterMutation } from "../../queries/accounts";
import { registerSchema } from "./schema";
import type { RegisterValues } from "./types";
import { defaultValues } from "./defaultValues";
import { toPayload } from "./mappers";
export function useRegisterForm(initial: Partial<RegisterValues> = {}) {
  const mutation = useRegisterMutation();
  const form = useForm<RegisterValues>({ resolver: zodResolver(registerSchema), defaultValues: { ...defaultValues, ...initial } });
  const submit = form.handleSubmit(async (values) => {
    try { await mutation.mutateAsync(toPayload(values));  } catch { /* Mutation state renders the error. */ }
  });
  return { form, submit, pending: mutation.isPending, error: mutation.error?.message, success: mutation.isSuccess };
}

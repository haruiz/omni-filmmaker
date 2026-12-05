"use client";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { useResendMutation } from "../../queries/accounts";
import { resendSchema } from "./schema";
import type { ResendValues } from "./types";
import { defaultValues } from "./defaultValues";
import { toPayload } from "./mappers";
export function useResendVerificationForm() {
  const mutation = useResendMutation();
  const form = useForm<ResendValues>({ resolver: zodResolver(resendSchema), defaultValues });
  return { form, submit: form.handleSubmit(async (values) => { try { await mutation.mutateAsync(toPayload(values)); } catch { /* Render mutation error. */ } }), pending: mutation.isPending, error: mutation.error?.message, success: mutation.isSuccess };
}

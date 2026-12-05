"use client";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { useResetPasswordMutation } from "../../queries/accounts";
import { schema } from "./schema";
import type { Values } from "./types";
import { defaultValues } from "./defaultValues";
import { toPayload } from "./mappers";
export function useResetPasswordForm(token:string) {
 const mutation=useResetPasswordMutation();
 const form=useForm<Values>({resolver:zodResolver(schema),defaultValues:{...defaultValues,token}});
 return {form,submit:form.handleSubmit(async(values)=>{try {await mutation.mutateAsync(toPayload(values));} catch { /* Display mutation error. */ }}),pending:mutation.isPending,error:mutation.error?.message,success:mutation.isSuccess};
}

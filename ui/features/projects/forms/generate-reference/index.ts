"use client";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useGenerateReference } from "../../queries/projects";

const schema=z.object({prompt:z.string().trim().min(1,"Describe the image you want.").max(4000,"Use at most 4,000 characters.")});

/** Own generation prompt, preview lifetime, and explicit image selection. */
export function useReferenceGeneration(onSelect:(file:File)=>void) {
  const form=useForm<z.infer<typeof schema>>({resolver:zodResolver(schema),defaultValues:{prompt:""}});
  const mutation=useGenerateReference();
  const generate=form.handleSubmit(async value=>{try{await mutation.mutateAsync(value.prompt);}catch{/* Mutation exposes the provider error. */}});
  const accept=()=>{if(mutation.data){onSelect(mutation.data);mutation.reset();}};
  return {form,generate,accept,preview:mutation.data,pending:mutation.isPending,error:mutation.error?.message};
}

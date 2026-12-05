"use client";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useGenerateDescription } from "../../queries/projects";

const schema=z.object({prompt:z.string().trim().min(1,"Describe your movie idea.").max(4000,"Use at most 4,000 characters.")});

/** Own generation prompt, preview lifetime, and explicit description selection. */
export function useDescriptionGeneration(onSelect:(description:string)=>void) {
  const form=useForm<z.infer<typeof schema>>({resolver:zodResolver(schema),defaultValues:{prompt:""}});
  const mutation=useGenerateDescription();
  const generate=form.handleSubmit(async value=>{try{await mutation.mutateAsync(value.prompt);}catch{/* Mutation exposes the provider error. */}});
  const accept=()=>{if(mutation.data){onSelect(mutation.data);mutation.reset();}};
  return {form,generate,accept,preview:mutation.data,pending:mutation.isPending,error:mutation.error?.message};
}

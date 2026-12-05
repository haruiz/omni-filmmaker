"use client";
import { useEffect,useRef,useState,type FormEvent,type RefObject } from "react";
import { useRouter } from "next/navigation";
import { useForm,useWatch,type UseFormReturn } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { useCreateProject } from "../../queries/projects";
import { imageDigest } from "../../services/projects";
import { createProjectSchema } from "./schema";
import type { CreateProjectValues } from "./types";
import { defaultValues } from "./defaultValues";
import { toPayload } from "./mappers";
/** Own project values, touched-field Zod feedback, and submission/upload state. */
export function useProjectCreateForm(): {
  form: UseFormReturn<CreateProjectValues>;
  submit: (event: FormEvent<HTMLFormElement>) => Promise<void>;
  preview: RefObject<HTMLImageElement | null>;
  hasImage: boolean;
  progress: number;
  pending: boolean;
  error: string | undefined;
  retrying: boolean;
} {
  const form=useForm<CreateProjectValues>({resolver:zodResolver(createProjectSchema),mode:"onTouched",reValidateMode:"onChange",defaultValues});
  const mutation=useCreateProject(),router=useRouter(),retry=useRef<{fingerprint:string;key:string}|null>(null);
  const image=useWatch({control:form.control,name:"image"});
  const preview=useRef<HTMLImageElement>(null);
  const [progress,setProgress]=useState(0);
  useEffect(()=>{if(!image||!preview.current)return;const url=URL.createObjectURL(image);preview.current.src=url;return()=>URL.revokeObjectURL(url);},[image]);
  const submit=(event:FormEvent<HTMLFormElement>)=>form.handleSubmit(async values=>{
    try {
      const digest=await imageDigest(values.image),payload=toPayload(values),fingerprint=JSON.stringify([payload,digest]);
      if(retry.current?.fingerprint!==fingerprint)retry.current={fingerprint,key:crypto.randomUUID()};
      setProgress(0);
      const project=await mutation.mutateAsync([payload,values.image,retry.current.key,digest,setProgress]);
      router.replace(`/projects/${project.id}`);router.refresh();
    } catch(error) {if(error instanceof Error)form.setError("root",{message:error.message});}
  })(event);
  return {form,submit,preview,hasImage:Boolean(image),progress,pending:mutation.isPending||form.formState.isSubmitting,error:form.formState.errors.root?.message,retrying:mutation.isError};
}

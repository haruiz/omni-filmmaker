"use client";
import { useForm, useWatch } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { createProjectSchema } from "../create-project/schema";
import { useEditProject } from "../../queries/projects";
import type { MovieProject } from "../../models/project";

const schema=createProjectSchema.pick({description:true,duration_seconds:true,language:true,video_type:true}).extend({image:createProjectSchema.shape.image.optional()});

/** Keep edit validation, optional image preview, and save orchestration out of presentation. */
export function useProjectEditForm(project:MovieProject,onSaved:()=>void) {
  const form=useForm<z.infer<typeof schema>>({resolver:zodResolver(schema),defaultValues:{description:project.description,duration_seconds:project.duration_seconds,language:project.language,video_type:project.video_type}});
  const image=useWatch({control:form.control,name:"image"});
  const mutation=useEditProject();
  const submit=form.handleSubmit(async value=>{try{await mutation.mutateAsync([project.id,project.revision,value.description,value.duration_seconds,value.language,value.video_type,value.image]);onSaved();}catch{/* Keep inputs and display mutation error for correction/retry. */}});
  return {form,submit,preview:image,pending:mutation.isPending,error:mutation.error?.message};
}

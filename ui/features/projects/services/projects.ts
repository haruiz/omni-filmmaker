"use client";
import { productionSchema } from "@/features/production/models/production";
import { requestJson,uploadFile,ApiError } from "@/lib/http/client";
import type { MovieProject,ProjectPage,CreationAttempt,VideoType } from "../models/project";
export type ProjectFields={title:string;description:string;duration_seconds:string;language:string;video_type:VideoType};
/** Save project inputs without starting production; the optional image uses multipart upload. */
export async function editProject(id:string, revision:string, description:string, duration:string, language:string, videoType:string, image?:File):Promise<MovieProject> {
  const body=new FormData(); body.set("revision",revision); body.set("description",description); body.set("duration_seconds",duration);
  body.set("language",language); body.set("video_type",videoType);
  if(image)body.set("file",image);
  const value=await requestJson<MovieProject>(`/api/projects/${encodeURIComponent(id)}`,{method:"PATCH",body});
  return {...value,production:productionSchema.parse(value.production)};
}
/** Generate a preview file that the user can explicitly select before saving. */
export async function generateReference(prompt:string):Promise<File> {
  const value=await requestJson<{data:string;content_type:string;filename:string}>("/api/reference-images/generate",{method:"POST",body:JSON.stringify({prompt})});
  const bytes=Uint8Array.from(atob(value.data),character=>character.charCodeAt(0));
  return new File([bytes],value.filename,{type:value.content_type});
}
export async function getProjects(cursor?:string) {const page = await requestJson<ProjectPage>(`/api/projects${cursor?`?cursor=${encodeURIComponent(cursor)}`:""}`); return {...page, items: page.items.map(item => ({...item, production: productionSchema.parse(item.production)}))};}
export async function getProject(id:string) {const value = await requestJson<MovieProject>(`/api/projects/${encodeURIComponent(id)}`); return {...value, production: productionSchema.parse(value.production)};}
/** Hash the selected original bytes before reservation; never send a user-chosen cloud path. */
export async function imageDigest(file:File):Promise<string> {return Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",await file.arrayBuffer()))).map(byte=>byte.toString(16).padStart(2,"0")).join("");}
export async function createProject(fields:ProjectFields,file:File,key:string,digest:string,onProgress:(value:number)=>void):Promise<MovieProject> {
  let attempt=await requestJson<CreationAttempt>("/api/project-attempts",{method:"POST",headers:{"Idempotency-Key":key},body:JSON.stringify({...fields,image:{filename:file.name,size_bytes:file.size,sha256:digest}})});
  if(attempt.project)return attempt.project;
  attempt=await uploadFile<CreationAttempt>(attempt.upload_path,file,onProgress);
  const deadline=Date.now()+600000;
  while(attempt.state!=="completed"&&Date.now()<deadline) {
    if(!["uploading","pending_upload"].includes(attempt.state)) throw new ApiError(409,"upload_incomplete","Upload is incomplete. Retry with the same image.");
    await new Promise(resolve=>setTimeout(resolve,2000));
    attempt=await requestJson<CreationAttempt>(`/api/project-attempts/${attempt.attempt_id}`);
  }
  if(!attempt.project)throw new ApiError(503,"upload_incomplete","Unable to confirm storage. Retry with the same image.");
  return attempt.project;
}

/** Request a draft without changing project inputs. */
export async function generateDescription(prompt:string):Promise<string> {
  const value=await requestJson<{description:string}>("/api/project-descriptions/generate",{method:"POST",body:JSON.stringify({prompt})});
  return value.description;
}

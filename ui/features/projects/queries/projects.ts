"use client";
import { useInfiniteQuery,useMutation,useQuery,useQueryClient } from "@tanstack/react-query";
import { needsPolling } from "@/features/production/models/production";
import type { MovieProject,ProjectPage } from "../models/project";
import { createProject,getProject,getProjects,editProject,generateReference,generateDescription } from "../services/projects";
export const projectKeys={all:["projects"] as const,detail:(id:string)=>["projects",id] as const};
export function useProjects(initial?:ProjectPage) {return useInfiniteQuery({queryKey:projectKeys.all,initialData:initial?{pages:[initial],pageParams:[undefined]}:undefined,initialPageParam:undefined as string|undefined,queryFn:({pageParam})=>getProjects(pageParam),getNextPageParam:page=>page.next_cursor??undefined,refetchInterval:q=>q.state.data?.pages.some(page=>page.items.some(item=>needsPolling(item.production)))?2000:false});}
export function useProject(id:string,initial?:MovieProject) {return useQuery({queryKey:projectKeys.detail(id),initialData:initial,queryFn:()=>getProject(id)});}
export function useCreateProject() {const client=useQueryClient();return useMutation({mutationFn:(args:Parameters<typeof createProject>)=>createProject(...args),onSuccess:()=>client.invalidateQueries({queryKey:projectKeys.all})});}
export function useEditProject() {const client=useQueryClient();return useMutation({mutationFn:(args:Parameters<typeof editProject>)=>editProject(...args),retry:false,onSuccess:async project=>{client.setQueryData(projectKeys.detail(project.id),project);client.setQueryData(["production",project.id],project.production);await client.invalidateQueries({queryKey:projectKeys.all});}});}
export function useGenerateReference() {return useMutation({mutationFn:generateReference,retry:false});}

/** Generate only on user request; never replay the provider call automatically. */
export function useGenerateDescription() {return useMutation({mutationFn:generateDescription,retry:false});}

import "server-only";
import { headers } from "next/headers";
import { redirect,notFound } from "next/navigation";
import { backendToken } from "@/lib/auth/token";
import { backendRequest } from "@/lib/http/server";
import { getAuthConfig } from "@/lib/auth/config";
import type { MovieProject,ProjectPage } from "../models/project";
/** Fetch initial private page data with cookie-only identity and backend ownership checks. */
async function read<T>(path:string):Promise<T> {
  const token=await backendToken(new Request(getAuthConfig().NEXTAUTH_URL,{headers:await headers()}));
  if(!token)redirect("/login");
  const response=await backendRequest(path,{},token);
  if(response.status===401)redirect("/login");
  if(response.status===404)notFound();
  if(!response.ok)throw new Error("Unable to load your movie workspace. Please retry.");
  return response.json();
}
export function getInitialProjects() {return read<ProjectPage>("/v1/projects");}
export function getInitialProject(id:string) {return read<MovieProject>(`/v1/projects/${encodeURIComponent(id)}`);}

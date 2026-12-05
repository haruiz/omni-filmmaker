import "server-only";
import { headers } from "next/headers";
import { notFound, redirect } from "next/navigation";
import { backendToken } from "@/lib/auth/token";
import { getAuthConfig } from "@/lib/auth/config";
import { backendRequest } from "@/lib/http/server";
import { productionSchema } from "../models/production";
/** Read validated owner-scoped initial status without exposing server credentials. */
export async function getInitialProduction(id: string) {
  const token = await backendToken(new Request(getAuthConfig().NEXTAUTH_URL, { headers: await headers() }));
  if (!token) redirect("/login");
  const response = await backendRequest(`/v1/projects/${encodeURIComponent(id)}/production`, {}, token);
  if (response.status === 401) redirect("/login");
  if (response.status === 404) notFound();
  if (!response.ok) throw new Error("Unable to load video production.");
  return productionSchema.parse(await response.json());
}

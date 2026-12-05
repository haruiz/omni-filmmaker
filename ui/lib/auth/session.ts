import "server-only";
import type { JWT } from "next-auth/jwt";
import { z } from "zod";
import { backendRequest } from "@/lib/http/server";

export const publicUser = z.object({ id: z.string(), email: z.string(), name: z.string().nullable() });
export const exchangeSchema = z.object({ user: publicUser, session_token: z.string(), expires_at: z.string() });
export type PublicSession = { user: z.infer<typeof publicUser>; expires: string };
/** Capture a trusted initial credential exchange; client-triggered updates cannot alter identity. */
export async function updatePrivateToken(input: { token: JWT; user?: { id: string; backend_token?: string; backend_expires_at?: string }; trigger?: string; session?: unknown }): Promise<JWT> {
  if (input.trigger === "update" || !input.user?.backend_token) return input.token;
  return { sub: input.user.id, backend_token: input.user.backend_token, backend_expires_at: input.user.backend_expires_at };
}
/** Validate with the backend on every projection; never return private bearer fields. */
export async function publicSession(token: JWT): Promise<PublicSession | null> {
  if (typeof token.backend_token !== "string" || typeof token.backend_expires_at !== "string" ||
    !Number.isFinite(Date.parse(token.backend_expires_at)) || Date.parse(token.backend_expires_at) <= Date.now()) return null;
  const response = await backendRequest("/v1/me", {}, token.backend_token);
  if (response.status === 401) return null;
  if (!response.ok) throw new Error("Session validation unavailable");
  return { user: publicUser.parse(await response.json()), expires: token.backend_expires_at };
}

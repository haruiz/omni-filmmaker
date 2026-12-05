import "server-only";
import { NextRequest } from "next/server";
import { getAuthConfig } from "@/lib/auth/config";
import { backendToken } from "@/lib/auth/token";
import { validCsrf } from "@/lib/auth/csrf";

export class BackendFailure extends Error {
  constructor(public status: number, public code: string, message: string) { super(message); }
}
/** Call a code-selected backend path; only constructed headers cross the service boundary. */
export async function backendRequest(path: string, init: RequestInit = {}, token?: string | null): Promise<Response> {
  if (!/^\/(v1|internal)\//.test(path) || path.includes("..") || path.includes("\\")) throw new Error("Invalid backend path");
  const config = getAuthConfig();
  const headers = new Headers(init.headers);
  headers.set("X-Service-Token", config.INTERNAL_API_SECRET);
  headers.delete("Authorization");
  if (token) headers.set("Authorization", `Bearer ${token}`);
  try {
    return await fetch(`${config.INTERNAL_API_URL}${path}`, { ...init, headers,
      cache: "no-store", redirect: "error", signal: init.signal ?? AbortSignal.timeout(30000) });
  } catch { throw new BackendFailure(503, "unavailable", "Service temporarily unavailable. Please retry."); }
}
/** Relay JSON endpoints using explicit paths and optional authenticated-session enforcement. */
export async function proxyJson(request: NextRequest, path: string, options: { anonymous?: boolean; revoke?: boolean; timeoutMs?: number } = {}): Promise<Response> {
  try {
    if (!["GET", "HEAD"].includes(request.method) && !(await validCsrf(request))) {
      return Response.json({ error: { code: "forbidden", message: "Refresh the form and retry." } }, { status: 403 });
    }
    const token = await backendToken(request);
    if (!options.anonymous && !options.revoke && !token) return Response.json({ error: { code: "unauthorized", message: "Please sign in again." } }, { status: 401 });
    let body: string | undefined;
    if (!["GET", "HEAD"].includes(request.method)) {
      const reader = request.body?.getReader();
      const chunks: Uint8Array[] = []; let size = 0;
      if (reader) {
        try {
          while (true) {
            const part = await reader.read(); if (part.done) break;
            size += part.value.length;
            if (size > 65536) { await reader.cancel(); return Response.json({ error: { code: "too_large", message: "Request too large." } }, { status: 413 }); }
            chunks.push(part.value);
          }
        } finally { reader.releaseLock(); }
      }
      body = Buffer.concat(chunks).toString("utf8");
    }
    const upstream = await backendRequest(path, { method: request.method, headers: { "Content-Type": "application/json", ...(request.headers.has("Idempotency-Key") ? { "Idempotency-Key": request.headers.get("Idempotency-Key")! } : {}) }, body, ...(options.timeoutMs ? {signal: AbortSignal.timeout(options.timeoutMs)} : {}) }, token);
    const headers = new Headers({ "Cache-Control": "private, no-store", "Content-Type": "application/json" });
    const retry = upstream.headers.get("Retry-After"); if (retry) headers.set("Retry-After", retry);
    return new Response(upstream.status === 204 ? null : upstream.body, { status: upstream.status, headers });
  } catch { return Response.json({ error: { code: "unavailable", message: "Service temporarily unavailable. Please retry." } }, { status: 503, headers: { "Cache-Control": "private, no-store" } }); }
}

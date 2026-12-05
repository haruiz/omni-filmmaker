import "server-only";
import { createHmac, randomBytes, timingSafeEqual } from "node:crypto";
import { NextRequest, NextResponse } from "next/server";
import { getAuthConfig } from "./config";
import { backendToken } from "./token";

const cookieName = "omni-csrf";
function signature(nonce: string, binding: string): string {
  return createHmac("sha256", getAuthConfig().NEXTAUTH_SECRET).update(JSON.stringify([nonce, binding])).digest("hex");
}
function equal(left: string, right: string): boolean {
  const a = Buffer.from(left), b = Buffer.from(right);
  return a.length === b.length && timingSafeEqual(a, b);
}
/** Issue a signed double-submit value bound to the current private session or anonymous form. */
export async function csrfResponse(request: NextRequest): Promise<NextResponse> {
  const config = getAuthConfig();
  const binding = (await backendToken(request)) ?? "anonymous";
  const existing = request.cookies.get(cookieName)?.value ?? "";
  const [oldNonce, oldMac, extra] = existing.split(".");
  const reusable = !extra && /^[a-f0-9]{64}$/.test(oldNonce ?? "") &&
    !!oldMac && equal(oldMac, signature(oldNonce, binding));
  // Concurrent tabs must not invalidate one another's already signed form token.
  // Authentication changes still require a new signature bound to the new session.
  const nonce = reusable ? oldNonce : randomBytes(32).toString("hex");
  const token = reusable ? existing : `${nonce}.${signature(nonce, binding)}`;
  const response = NextResponse.json({ token }, { headers: { "Cache-Control": "private, no-store" } });
  response.cookies.set(cookieName, token, { httpOnly: true, secure: config.NEXTAUTH_URL.startsWith("https:"), sameSite: "strict", path: "/", maxAge: 3600 });
  return response;
}
/** Verify exact Origin, cookie/header agreement and session binding before mutation bodies are read. */
export async function validCsrf(request: NextRequest): Promise<boolean> {
  if (request.headers.get("origin") !== getAuthConfig().NEXTAUTH_URL) return false;
  const header = request.headers.get("x-csrf-token") ?? "";
  const cookie = request.cookies.get(cookieName)?.value ?? "";
  if (!header || !equal(header, cookie)) return false;
  const [nonce, mac, extra] = header.split(".");
  if (!nonce || !mac || extra || !/^[a-f0-9]{64}$/.test(nonce)) return false;
  return equal(mac, signature(nonce, (await backendToken(request)) ?? "anonymous"));
}

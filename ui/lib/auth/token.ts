import "server-only";
import { getToken } from "next-auth/jwt";
import { NextRequest } from "next/server";
import { getAuthConfig } from "./config";
/** Decode library-managed cookies, including chunks; never accept browser Authorization. */
export async function backendToken(request: Request): Promise<string | null> {
  const config = getAuthConfig();
  const clean = new NextRequest(config.NEXTAUTH_URL, {
    headers: { cookie: request.headers.get("cookie") ?? "" },
  });
  const token = await getToken({ req: clean, secret: config.NEXTAUTH_SECRET,
    secureCookie: config.NEXTAUTH_URL.startsWith("https:") });
  return typeof token?.backend_token === "string" ? token.backend_token : null;
}

import { NextRequest } from "next/server";
import { proxyJson } from "@/lib/http/server";

export const runtime = "nodejs";
export const maxDuration = 90;

/** Generate a private draft using server-side credentials and authenticated proxy checks. */
export async function POST(request: NextRequest) {
  return proxyJson(request, "/v1/project-descriptions/generate", { timeoutMs: 90000 });
}

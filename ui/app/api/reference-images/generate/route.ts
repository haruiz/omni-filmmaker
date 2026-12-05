import { NextRequest } from "next/server";
import { proxyJson } from "@/lib/http/server";

export const runtime = "nodejs";
export const maxDuration = 150;

/** Generate an authenticated private preview; provider credentials stay on the backend. */
export async function POST(request: NextRequest) {
  return proxyJson(request, "/v1/reference-images/generate", { timeoutMs: 150000 });
}

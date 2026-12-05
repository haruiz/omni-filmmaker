import { NextRequest } from "next/server";
import { proxyJson } from "@/lib/http/server";

/** Relay an explicit owner-authorized combination of saved videos. */
export async function POST(request: NextRequest, context: { params: Promise<{ id: string; attemptId: string }> }) {
  const p = await context.params;
  return proxyJson(request, `/v1/projects/${encodeURIComponent(p.id)}/productions/${encodeURIComponent(p.attemptId)}/combine`, { timeoutMs: 300000 });
}

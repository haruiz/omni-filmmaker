import { NextRequest } from "next/server";
import { proxyJson } from "@/lib/http/server";

/** Relay an owner's edited clip storyboard; nothing is generated. */
export async function PUT(request: NextRequest, context: { params: Promise<{ id: string; attemptId: string; chunkId: string }> }) {
  const p = await context.params;
  return proxyJson(request, `/v1/projects/${encodeURIComponent(p.id)}/productions/${encodeURIComponent(p.attemptId)}/chunks/${encodeURIComponent(p.chunkId)}/script`);
}

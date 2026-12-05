import { NextRequest } from "next/server";
import { proxyJson } from "@/lib/http/server";

/** Relay one owner-authorized paid replacement generation for a single clip. */
export async function POST(request: NextRequest, context: { params: Promise<{ id: string; attemptId: string; chunkId: string }> }) {
  const p = await context.params;
  return proxyJson(request, `/v1/projects/${encodeURIComponent(p.id)}/productions/${encodeURIComponent(p.attemptId)}/chunks/${encodeURIComponent(p.chunkId)}/regenerate`);
}

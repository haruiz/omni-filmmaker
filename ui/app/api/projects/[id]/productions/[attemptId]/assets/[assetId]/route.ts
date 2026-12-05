import { NextRequest } from "next/server";
import { proxyProductionMedia } from "@/lib/http/production-media";
export async function GET(request: NextRequest, context: { params: Promise<{ id: string; attemptId: string; assetId: string }> }) {
  const { id, attemptId, assetId } = await context.params;
  return proxyProductionMedia(request, `/v1/projects/${encodeURIComponent(id)}/productions/${encodeURIComponent(attemptId)}/assets/${encodeURIComponent(assetId)}`);
}
export const HEAD = GET;

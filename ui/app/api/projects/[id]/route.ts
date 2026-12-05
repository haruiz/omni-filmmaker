import { NextRequest } from "next/server";
import { proxyJson } from "@/lib/http/server";
import { proxyUpload } from "@/lib/http/uploads";
export const runtime="nodejs";
export async function GET(request:NextRequest, context:RouteContext<"/api/projects/[id]">) { return proxyJson(request,`/v1/projects/${encodeURIComponent((await context.params).id)}`); }
export async function PATCH(request:NextRequest, context:RouteContext<"/api/projects/[id]">) { return proxyUpload(request,(await context.params).id,true); }

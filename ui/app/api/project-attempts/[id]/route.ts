import { NextRequest } from "next/server";
import { proxyJson } from "@/lib/http/server";
export const runtime="nodejs";
export async function GET(request:NextRequest, context:RouteContext<"/api/project-attempts/[id]">) { return proxyJson(request,`/v1/project-attempts/${encodeURIComponent((await context.params).id)}`); }

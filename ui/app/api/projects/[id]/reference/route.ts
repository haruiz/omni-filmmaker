import { NextRequest } from "next/server";
import { proxyPreview } from "@/lib/http/uploads";
export const runtime="nodejs";
export async function GET(request:NextRequest,context:RouteContext<"/api/projects/[id]/reference">) {return proxyPreview(request,(await context.params).id);}

import { NextRequest } from "next/server";
import { proxyUpload } from "@/lib/http/uploads";
export const runtime="nodejs";
export async function PUT(request:NextRequest,context:RouteContext<"/api/project-attempts/[id]/reference">) {return proxyUpload(request,(await context.params).id);}

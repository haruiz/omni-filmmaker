import { NextRequest } from "next/server";
import { proxyJson } from "@/lib/http/server";
export async function GET(request:NextRequest,context:{params:Promise<{id:string;attemptId:string}>}) {const p=await context.params;return proxyJson(request,`/v1/projects/${encodeURIComponent(p.id)}/productions/${encodeURIComponent(p.attemptId)}/review`);}
export async function POST(request:NextRequest,context:{params:Promise<{id:string;attemptId:string}>}) {const p=await context.params;return proxyJson(request,`/v1/projects/${encodeURIComponent(p.id)}/productions/${encodeURIComponent(p.attemptId)}/review`);}

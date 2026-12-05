import { NextRequest } from "next/server";
import { proxyJson } from "@/lib/http/server";
export const runtime="nodejs";
export async function GET(request:NextRequest) {return proxyJson(request,"/v1/me");}

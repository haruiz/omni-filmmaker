import { NextRequest } from "next/server";
import { proxyJson } from "@/lib/http/server";
export const runtime="nodejs";
export async function GET(request:NextRequest) {
  const query=new URLSearchParams();
  for(const key of ["limit","cursor"]) {const value=request.nextUrl.searchParams.get(key);if(value)query.set(key,value);}
  return proxyJson(request,`/v1/projects?${query}`);
}

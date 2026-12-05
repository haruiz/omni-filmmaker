import NextAuth from "next-auth";
import { NextRequest } from "next/server";
import { authOptions } from "@/lib/auth/options";
export const runtime = "nodejs";
export async function GET(request: NextRequest, context: RouteContext<"/api/auth/[...nextauth]">): Promise<Response> {
  return NextAuth(request, context, authOptions());
}
export async function POST(request: NextRequest, context: RouteContext<"/api/auth/[...nextauth]">): Promise<Response> {
  const options=authOptions();
  const revoke=options.events?.signOut;
  let revocationFailed=false;
  options.events={...options.events,async signOut(message) {
    try { await revoke?.(message); } catch { revocationFailed=true; throw new Error("SessionRevocationUnavailable"); }
  }};
  const response=await NextAuth(request,context,options);
  // NextAuth v4 catches signOut event failures and still clears cookies. Keep the
  // original cookie if authoritative revocation failed, including direct library calls.
  if(revocationFailed) return Response.json({error:"SessionRevocationUnavailable",message:"Unable to confirm sign out. Please retry."},{status:503,headers:{"Cache-Control":"private, no-store"}});
  return response;
}

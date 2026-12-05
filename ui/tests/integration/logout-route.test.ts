import { describe,it,expect,vi } from "vitest";
const {signOut}=vi.hoisted(()=>({signOut:vi.fn()}));
vi.mock("@/lib/auth/options",()=>({authOptions:()=>({events:{signOut}})}));
vi.mock("next-auth",()=>({default:async (_request:unknown,_context:unknown,options:{events:{signOut:(value:object)=>Promise<void>}})=>{
 try {await options.events.signOut({token:{}});}catch{/* NextAuth v4 swallows event failures. */}
 return new Response(null,{headers:{"Set-Cookie":"next-auth.session-token=; Max-Age=0"}});
}}));
import { POST } from "@/app/api/auth/[...nextauth]/route";
import { NextRequest } from "next/server";
describe("direct NextAuth logout",()=>{
 it("retains cookies when authoritative revocation fails",async()=>{
 signOut.mockRejectedValueOnce(new Error("private backend details"));
 const response=await POST(new NextRequest("http://localhost:3000/api/auth/signout",{method:"POST"}),{params:Promise.resolve({nextauth:["signout"]})});
 expect(response.status).toBe(503);expect(response.headers.get("set-cookie")).toBeNull();expect(await response.text()).not.toContain("private backend details");
 });
 it("clears cookies after confirmed revocation",async()=>{
 signOut.mockResolvedValueOnce(undefined);
 const response=await POST(new NextRequest("http://localhost:3000/api/auth/signout",{method:"POST"}),{params:Promise.resolve({nextauth:["signout"]})});
 expect(response.headers.get("set-cookie")).toContain("Max-Age=0");
 });
});

"use client";
import { signOut } from "next-auth/react";
import { requestJson } from "@/lib/http/client";
/** Confirm authoritative revocation before clearing NextAuth's browser cookie. */
export async function logout():Promise<void> {
  await requestJson<void>("/api/session/revoke",{method:"POST"});
  await signOut({redirect:false,callbackUrl:"/login"});
}

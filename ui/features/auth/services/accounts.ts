"use client";
import { signIn } from "next-auth/react";
import { requestJson, ApiError } from "@/lib/http/client";
export type Credentials = { email: string; password: string };
/** Request a generic account registration acknowledgment. */
export function registerAccount(values: Credentials) { return requestJson<{ message: string }>("/api/account/register", { method: "POST", body: JSON.stringify(values) }); }
/** Request another verification message, with account-existence-neutral response. */
export function resendVerification(email: string) { return requestJson<{ message: string }>("/api/account/verification/resend", { method: "POST", body: JSON.stringify({ email }) }); }
/** Consume an explicitly confirmed verification token. */
export function verifyEmail(token: string) { return requestJson<void>("/api/account/verify", { method: "POST", body: JSON.stringify({ token }) }); }
/** Use NextAuth's credentials/CSRF flow; never store backend tokens in browser state. */
export async function credentialSignIn(values: Credentials): Promise<void> {
  const result = await signIn("credentials", { ...values, redirect: false, callbackUrl: "/projects" });
  if (!result?.ok || result.error) throw new ApiError(result?.status ?? 503, result?.error ?? "signin_failed",
    result?.error === "TooManyAttempts" ? "Too many attempts. Please try again later." : "Unable to sign in. Check your credentials and verify your email.");
}

/** Request account-existence-neutral password recovery mail. */
export function forgotPassword(values: {email:string}) { return requestJson<{message:string}>("/api/account/password/forgot",{method:"POST",body:JSON.stringify(values)}); }
/** Consume a reset proof and revoke existing sessions. */
export function resetPassword(values: {token:string;password:string}) { return requestJson<void>("/api/account/password/reset",{method:"POST",body:JSON.stringify(values)}); }

import "server-only";
import GoogleProvider from "next-auth/providers/google";
import GitHubProvider from "next-auth/providers/github";
import type { Account, Profile } from "next-auth";
import type { JWT } from "next-auth/jwt";
import { z } from "zod";
import { getAuthConfig } from "./config";
import { backendRequest } from "@/lib/http/server";
import { exchangeSchema } from "./session";

/** Read GitHub's authenticated email list; never trust its public profile email. */
export async function verifiedGithubEmail(accessToken: string): Promise<string | null> {
  const response=await fetch("https://api.github.com/user/emails", { headers: { Authorization: `Bearer ${accessToken}`, Accept: "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28" }, cache: "no-store", redirect: "error", signal: AbortSignal.timeout(15000) });
  if (!response.ok) throw new Error("ProviderEmailUnavailable");
  const emails=z.array(z.object({ email:z.string().email(), verified:z.boolean(), primary:z.boolean() })).parse(await response.json());
  return emails.filter((item)=>item.verified).sort((a,b)=>Number(b.primary)-Number(a.primary)||a.email.localeCompare(b.email))[0]?.email ?? null;
}
/** Configure only the explicitly requested Google and GitHub providers. */
export function oauthProviders() {
  const config=getAuthConfig();
  return [GoogleProvider({ clientId:config.GOOGLE_CLIENT_ID, clientSecret:config.GOOGLE_CLIENT_SECRET, allowDangerousEmailAccountLinking:false }),
    GitHubProvider({ clientId:config.GITHUB_CLIENT_ID, clientSecret:config.GITHUB_CLIENT_SECRET, allowDangerousEmailAccountLinking:false, authorization:{params:{scope:"read:user user:email"}} })];
}
/** Exchange only a library-validated initial callback; discard provider tokens afterward. */
export async function providerToken(account: Account, profile?: Profile): Promise<JWT> {
  let email: string | null=null, verified=false;
  if (account.provider==="google") {
    const parsed=z.object({ email:z.string().email().optional(), email_verified:z.boolean().optional() }).parse(profile);
    email=parsed.email ?? null; verified=parsed.email_verified===true;
  } else if (account.provider==="github" && account.access_token) {
    email=await verifiedGithubEmail(account.access_token); verified=email!==null;
  } else { throw new Error("UnsupportedProvider"); }
  const response=await backendRequest("/internal/auth/provider", {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({ provider:account.provider,subject:account.providerAccountId,email,email_verified:verified,name:profile?.name ?? null })});
  if (response.status===409) throw new Error("SignInMethodConflict");
  if (response.status===403) throw new Error("VerifiedEmailRequired");
  if (!response.ok) throw new Error("ProviderSignInUnavailable");
  const value=exchangeSchema.parse(await response.json());
  return { sub:value.user.id, backend_token:value.session_token, backend_expires_at:value.expires_at };
}

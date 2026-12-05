import "server-only";
import type { NextAuthOptions } from "next-auth";
import CredentialsProvider from "next-auth/providers/credentials";
import { oauthProviders, providerToken } from "./providers";
import { getAuthConfig } from "./config";
import { backendRequest } from "@/lib/http/server";
import { exchangeSchema, updatePrivateToken, publicSession } from "./session";

/** Build NextAuth.js v4 options lazily so build-time imports never require deployment secrets. */
export function authOptions(): NextAuthOptions {
  const config = getAuthConfig();
  return {
    secret: config.NEXTAUTH_SECRET,
    session: { strategy: "jwt", maxAge: 7 * 24 * 3600 },
    pages: { signIn: "/login", error: "/login" },
    providers: [CredentialsProvider({
      name: "Email and password", credentials: { email: { label: "Email", type: "email" }, password: { label: "Password", type: "password" } },
      async authorize(credentials, request) {
        if (!credentials?.email || !credentials.password) return null;
        // This header is used only when deployment explicitly guarantees ingress overwrites it.
        const source = process.env.TRUST_INGRESS_CLIENT_IP === "true"
          ? String(request.headers?.["x-omni-client-ip"] ?? "unattributed").slice(0, 256) : "direct";
        const response = await backendRequest("/internal/auth/credentials", { method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ email: credentials.email, password: credentials.password, source_id: source }) });
        if (response.status === 401 || response.status === 422) return null;
        if (response.status === 429) throw new Error("TooManyAttempts");
        if (!response.ok) throw new Error("SignInUnavailable");
        const value = exchangeSchema.parse(await response.json());
        return { id: value.user.id, name: value.user.name, email: value.user.email,
          backend_token: value.session_token, backend_expires_at: value.expires_at };
      },
    }), ...oauthProviders()],
    events: {
      async signOut(message) {
        if ("token" in message && typeof message.token?.backend_token === "string") {
          const response=await backendRequest("/v1/session/revoke",{method:"POST"},message.token.backend_token);
          if(!response.ok)throw new Error("SessionRevocationUnavailable");
        }
      },
    },
    callbacks: {
      async jwt(input) {
        if (input.trigger !== "update" && input.account && ["google","github"].includes(input.account.provider)) return providerToken(input.account,input.profile);
        return updatePrivateToken(input);
      },
      async session({ token }) {
        const session = await publicSession(token);
        if (!session) throw new Error("SessionExpired");
        return session;
      },
      async redirect({ url, baseUrl }) {
        const destination = new URL(url, baseUrl);
        return destination.origin === baseUrl ? destination.href : `${baseUrl}/projects`;
      },
    },
    logger: { error(code, metadata) {
      const error = metadata instanceof Error ? metadata : metadata?.error;
      const message = error instanceof Error ? error.message : "";
      const known = ["SignInMethodConflict", "VerifiedEmailRequired", "ProviderSignInUnavailable", "fetch failed", "SessionExpired"];
      console.error("Authentication error", code, known.includes(message) ? message : "Check provider callback configuration and backend availability");
    }, warn(code) { console.warn("Authentication warning", code); }, debug() {} },
  };
}

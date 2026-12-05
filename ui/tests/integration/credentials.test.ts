// @vitest-environment node
import { expect, it, vi } from "vitest";
import { updatePrivateToken, publicSession } from "@/lib/auth/session";
import { registerSchema } from "@/features/auth/forms/register/schema";

it("requires a valid email and 15-character password", () => {
  expect(registerSchema.safeParse({ email: "invalid", password: "short" }).success).toBe(false);
  expect(registerSchema.safeParse({ email: "one@example.test", password: "long test password" }).success).toBe(true);
});
it("ignores client identity updates and never extends the backend expiry", async () => {
  const token = { backend_token: "private", backend_expires_at: "2026-09-09T00:00:00Z", sub: "owner" };
  expect(await updatePrivateToken({ token, trigger: "update", session: { sub: "attacker", backend_token: "forged" } })).toEqual(token);
});
it("exposes only backend-validated public identity and expiration", async () => {
  vi.stubEnv("NEXTAUTH_URL", "http://localhost:3000"); vi.stubEnv("NEXTAUTH_SECRET", "s".repeat(32));
  vi.stubEnv("INTERNAL_API_URL", "http://127.0.0.1:8000"); vi.stubEnv("INTERNAL_API_SECRET", "k".repeat(32));
  for (const name of ["GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GITHUB_CLIENT_ID", "GITHUB_CLIENT_SECRET"]) vi.stubEnv(name, "test");
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ id: "owner", email: "one@example.test", name: "One" }))));
  try {
    const value = await publicSession({ backend_token: "never-expose", backend_expires_at: "2099-01-01T00:00:00Z" });
    expect(value).toEqual({ user: { id: "owner", email: "one@example.test", name: "One" }, expires: "2099-01-01T00:00:00Z" });
    expect(JSON.stringify(value)).not.toContain("never-expose");
    expect(await publicSession({ backend_token: "expired", backend_expires_at: "2000-01-01T00:00:00Z" })).toBeNull();
  } finally { vi.unstubAllGlobals(); }
});

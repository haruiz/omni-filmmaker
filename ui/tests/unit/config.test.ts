import { describe, expect, it, vi } from "vitest";
import { getAuthConfig } from "@/lib/auth/config";
function configure() {
  for (const [key, value] of Object.entries({ NEXTAUTH_URL: "http://localhost:3000",
    NEXTAUTH_SECRET: "s".repeat(32), INTERNAL_API_URL: "http://127.0.0.1:8000",
    INTERNAL_API_SECRET: "k".repeat(32), GOOGLE_CLIENT_ID: "test", GOOGLE_CLIENT_SECRET: "test",
    GITHUB_CLIENT_ID: "test", GITHUB_CLIENT_SECRET: "test" })) vi.stubEnv(key, value);
}
describe("server configuration", () => {
  it("accepts only the exact private Compose API endpoint", () => {
    configure(); vi.stubEnv("INTERNAL_API_URL", "http://api:8000");
    expect(getAuthConfig().INTERNAL_API_URL).toBe("http://api:8000");
    vi.stubEnv("INTERNAL_API_URL", "http://external.example:8000");
    expect(getAuthConfig).toThrow("INTERNAL_API_URL");
    vi.stubEnv("INTERNAL_API_URL", "http://api:8000/path");
    expect(getAuthConfig).toThrow("INTERNAL_API_URL");
    vi.stubEnv("INTERNAL_API_URL", "http://api:8000");
    vi.stubEnv("NEXTAUTH_URL", "http://api:8000");
    expect(getAuthConfig).toThrow("NEXTAUTH_URL");
  });
  it("accepts explicit development configuration", () => {
    configure(); expect(getAuthConfig().NEXTAUTH_URL).toBe("http://localhost:3000");
  });
  it("rejects non-origin URLs and conceals invalid secret values", () => {
    configure(); vi.stubEnv("NEXTAUTH_URL", "https://example.test/path");
    vi.stubEnv("NEXTAUTH_SECRET", "do-not-print");
    expect(getAuthConfig).toThrow("NEXTAUTH_URL");
    expect(getAuthConfig).not.toThrow("do-not-print");
  });
});

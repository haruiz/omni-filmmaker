// @vitest-environment node
import { describe, it, expect, vi } from "vitest";
import { NextRequest } from "next/server";
import { encode } from "next-auth/jwt";
import { csrfResponse, validCsrf } from "@/lib/auth/csrf";
import { backendToken } from "@/lib/auth/token";

function configure() {
  for (const [key, value] of Object.entries({ NEXTAUTH_URL: "http://localhost:3000", NEXTAUTH_SECRET: "s".repeat(32), INTERNAL_API_URL: "http://127.0.0.1:8000", INTERNAL_API_SECRET: "k".repeat(32), GOOGLE_CLIENT_ID: "test", GOOGLE_CLIENT_SECRET: "test", GITHUB_CLIENT_ID: "test", GITHUB_CLIENT_SECRET: "test" })) vi.stubEnv(key, value);
}
describe("CSRF and private cookie boundary", () => {
  it("requires exact origin and signed matching double-submit value", async () => {
    configure(); const response = await csrfResponse(new NextRequest("http://localhost:3000/api/csrf"));
    const { token } = await response.json();
    const headers = { origin: "http://localhost:3000", cookie: `omni-csrf=${token}`, "x-csrf-token": token };
    expect(await validCsrf(new NextRequest("http://localhost:3000/api/account/register", { headers }))).toBe(true);
    expect(await validCsrf(new NextRequest("http://localhost:3000/api/account/register", { headers: { ...headers, origin: "https://attacker.test" } }))).toBe(false);
    expect(await validCsrf(new NextRequest("http://localhost:3000/api/account/register", { headers: { ...headers, "x-csrf-token": "forged" } }))).toBe(false);
  });
  it("decodes chunked cookies but refuses a browser Authorization token", async () => {
    configure(); const encoded = await encode({ secret: "s".repeat(32), token: { backend_token: "private-bearer" } });
    expect(await backendToken(new NextRequest("http://localhost:3000", { headers: { Authorization: `Bearer ${encoded}` } }))).toBeNull();
    const midpoint = Math.floor(encoded.length/2);
    const cookie = `next-auth.session-token.0=${encoded.slice(0,midpoint)}; next-auth.session-token.1=${encoded.slice(midpoint)}`;
    expect(await backendToken(new NextRequest("http://localhost:3000", { headers: { cookie } }))).toBe("private-bearer");
  });
});

it("invalidates anonymous CSRF after sign-in and overwrites forged forwarding headers", async () => {
  configure();
  const response = await csrfResponse(new NextRequest("http://localhost:3000/api/csrf"));
  const { token } = await response.json();
  const encrypted = await encode({ secret: "s".repeat(32), token: { backend_token: "new-session" } });
  const headers = { origin: "http://localhost:3000", cookie: `omni-csrf=${token}; next-auth.session-token=${encrypted}`, "x-csrf-token": token };
  expect(await validCsrf(new NextRequest("http://localhost:3000/api/account/register", { headers }))).toBe(false);
  const fetchMock = vi.fn().mockResolvedValue(new Response("{}"));
  vi.stubGlobal("fetch", fetchMock);
  try {
    const { backendRequest } = await import("@/lib/http/server");
    await backendRequest("/v1/me", { headers: { Authorization: "Bearer attacker", "X-Service-Token": "attacker" } }, "trusted");
    const forwarded = fetchMock.mock.calls[0][1].headers as Headers;
    expect(forwarded.get("Authorization")).toBe("Bearer trusted");
    expect(forwarded.get("X-Service-Token")).toBe("k".repeat(32));
  } finally { vi.unstubAllGlobals(); }
});

it("keeps concurrent tabs valid within a session and rotates on session change", async () => {
  configure();
  const encrypted=await encode({secret:"s".repeat(32),token:{backend_token:"first-session"}});
  const sessionCookie=`next-auth.session-token=${encrypted}`;
  const first=await (await csrfResponse(new NextRequest("http://localhost:3000/api/csrf",{headers:{cookie:sessionCookie}}))).json();
  const headers={cookie:`${sessionCookie}; omni-csrf=${first.token}`};
  const responses=await Promise.all([1,2].map(()=>csrfResponse(new NextRequest("http://localhost:3000/api/csrf",{headers}))));
  expect((await Promise.all(responses.map(response=>response.json()))).map(value=>value.token)).toEqual([first.token,first.token]);
  const next=await encode({secret:"s".repeat(32),token:{backend_token:"second-session"}});
  const changed=await (await csrfResponse(new NextRequest("http://localhost:3000/api/csrf",{headers:{cookie:`next-auth.session-token=${next}; omni-csrf=${first.token}`}}))).json();
  expect(changed.token).not.toBe(first.token);
});

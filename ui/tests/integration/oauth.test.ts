// @vitest-environment node
import { expect, it, vi } from "vitest";
import { verifiedGithubEmail } from "@/lib/auth/providers";
it("selects a verified primary GitHub address over unverified and fallback entries", async () => {
  const fetcher=vi.fn().mockResolvedValue(new Response(JSON.stringify([
    {email:"unverified@example.com",verified:false,primary:true},
    {email:"fallback@example.com",verified:true,primary:false},
    {email:"primary@example.com",verified:true,primary:true},
  ])));
  vi.stubGlobal("fetch",fetcher);
  try {
    expect(await verifiedGithubEmail("provider-access")).toBe("primary@example.com");
    expect(fetcher.mock.calls[0][1].headers.Authorization).toBe("Bearer provider-access");
  } finally {vi.unstubAllGlobals();}
});
it("rejects an email lookup failure without substituting public profile email", async () => {
  vi.stubGlobal("fetch",vi.fn().mockResolvedValue(new Response("{}",{status:403})));
  try {await expect(verifiedGithubEmail("provider-access")).rejects.toThrow();}
  finally {vi.unstubAllGlobals();}
});

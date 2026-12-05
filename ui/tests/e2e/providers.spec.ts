import { test, expect } from "@playwright/test";
test("NextAuth advertises only credentials, Google and GitHub", async ({ page }) => {
  await page.goto("/login");
  await expect(page.getByRole("button",{name:"Continue with Google"})).toBeVisible();
  await expect(page.getByRole("button",{name:"Continue with GitHub"})).toBeVisible();
  const providers=await (await page.request.get("/api/auth/providers")).json();
  expect(Object.keys(providers).sort()).toEqual(["credentials","github","google"]);
});
test("untrusted OAuth callback cannot establish a session", async ({ page }) => {
  await page.goto("/api/auth/callback/google?code=forged&state=forged");
  await expect(page).toHaveURL((url) => url.pathname === "/login" && url.searchParams.has("error"));
  const session=await (await page.request.get("/api/auth/session")).json();
  expect(session.user).toBeUndefined();
});

import { test,expect } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { resolve } from "node:path";
import { registerAndLogin,createMovie } from "./helpers/auth";
test("reset GET leaves proof unused and POST revokes the existing session",async({page,context})=>{
 const email=`reset-${Date.now()}@example.com`;
 await registerAndLogin(page,email);
 const projectUrl=await createMovie(page,"Preserved after reset");
 const replay=(await context.cookies()).filter(c=>c.name.startsWith("next-auth.session-token")).map(c=>`${c.name}=${c.value}`).join("; ");
 await page.goto("/forgot-password");await page.getByLabel("Email",{exact:true}).fill(email);await page.getByRole("button",{name:"Send reset link"}).click();await expect(page.locator(".MuiAlert-root")).toContainText("If eligible");
 const root=resolve(process.cwd(),"..");
 const link=execFileSync(resolve(root,".venv/bin/python"),[resolve(root,"tests/e2e_support.py"),email],{env:process.env,cwd:root,encoding:"utf8"}).trim();
 await page.goto(link);await page.reload();
 await page.getByLabel("New password").fill("a new browser reset password");await page.getByRole("button",{name:"Reset password",exact:true}).click();await expect(page.locator(".MuiAlert-root")).toContainText("Your password has been reset");
 expect((await page.request.get("/api/projects",{headers:{Cookie:replay}})).status()).toBe(401);
 await page.goto(link);await page.getByLabel("New password").fill("another browser reset password");await page.getByRole("button",{name:"Reset password",exact:true}).click();await expect(page.locator(".MuiAlert-root")).toContainText("invalid or expired");
 await page.goto("/login");await page.getByLabel("Email",{exact:true}).fill(email);await page.getByLabel("Password",{exact:true}).fill("a new browser reset password");await page.getByRole("button",{name:"Sign in",exact:true}).click();await expect(page).toHaveURL(/\/projects$/);
 await page.goto(projectUrl);await expect(page.getByRole("img",{name:"Project reference"})).toBeVisible();
});

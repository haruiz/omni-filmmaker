import { test, expect } from "@playwright/test";
// Project browser fixture setup is implemented with the project API before this scenario runs.
test("requires authentication before project creation", async ({ page }) => {
  await page.goto("/projects/new");
  await expect(page).toHaveURL(/\/login/);
});

import { execFileSync } from "node:child_process";
import { resolve } from "node:path";

test("create, retry and reopen exact settings with original reference", async ({ page }) => {
  const email=`project-${Date.now()}@example.com`, password="a long project test password";
  await page.goto("/register");
  await page.getByLabel("Email",{exact:true}).fill(email);
  await page.getByLabel("Password",{exact:true}).fill(password);
  await page.getByRole("button",{name:"Create your account"}).click();
  await expect(page.getByText("If eligible, check your email for the next step.")).toBeVisible();
  const root=resolve(process.cwd(),"..");
  const link=execFileSync(resolve(root,".venv/bin/python"),[resolve(root,"tests/e2e_support.py"),email],{env:process.env,cwd:root,encoding:"utf8"}).trim();
  await page.goto(link);
  await page.getByRole("button",{name:"Verify your email",exact:true}).click();
  await expect(page.getByText("Your email is verified. You can sign in.")).toBeVisible();
  await page.goto("/login");
  await page.getByLabel("Email",{exact:true}).fill(email);
  await page.getByLabel("Password",{exact:true}).fill(password);
  await page.getByRole("button",{name:"Sign in",exact:true}).click();
  await expect(page).toHaveURL(/\/projects$/);
  const destinations=new Set<string>();
  for (const [index,type] of ["narrative","dialogue","mixed"].entries()) {
    await page.goto("/projects/new");
    await page.getByRole("button",{name:"Create project",exact:true}).click();
    await expect(page.getByText("Enter a project title.")).toBeVisible();
    await page.getByLabel("Title",{exact:true}).fill("The Age of Empires");
    await page.getByLabel("Description",{exact:true}).fill("A shared journey");
    await page.getByLabel("Duration in seconds",{exact:true}).fill("123.4567890123456789");
    await page.getByLabel("Language",{exact:true}).fill("Spanish");
    await page.getByLabel("Video type",{exact:true}).selectOption(type);
    await page.getByLabel("Reference image",{exact:true}).setInputFiles(resolve(root,"tests/fixtures/reference.png"));
    if (index===0) await page.route("**/api/project-attempts/*/reference",route=>route.abort(),{times:1});
    await page.getByRole("button",{name:"Create project",exact:true}).click();
    if (index===0) {
      await expect(page.getByRole("alert").filter({hasText:"Upload interrupted"})).toBeVisible();
      await page.getByRole("button",{name:"Retry",exact:true}).click();
    }
    await expect(page).toHaveURL(/\/projects\/[a-f0-9-]+$/);
    destinations.add(page.url());
    await page.reload();
    await expect(page.getByText("123.4567890123456789 seconds",{exact:true})).toBeVisible();
    await expect(page.getByText("Spanish",{exact:true})).toBeVisible();
    await expect(page.getByRole("img",{name:"Project reference"})).toBeVisible();
  }
  await page.screenshot({path:"/private/tmp/omni-auth-project.png",fullPage:true});
  expect(destinations.size).toBe(3);
  await page.goto("/projects");
  await expect(page.getByRole("link",{name:"The Age of Empires",exact:true})).toHaveCount(3);
});

import { expect,type Page } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { resolve } from "node:path";
export async function registerAndLogin(page:Page,email:string,password="a long browser test password") {
 await page.goto("/register");await page.getByLabel("Email",{exact:true}).fill(email);await page.getByLabel("Password",{exact:true}).fill(password);
 await page.getByRole("button",{name:"Create your account"}).click();await expect(page.getByText("If eligible, check your email for the next step.")).toBeVisible();
 const root=resolve(process.cwd(),"..");
 const link=execFileSync(resolve(root,".venv/bin/python"),[resolve(root,"tests/e2e_support.py"),email],{env:process.env,cwd:root,encoding:"utf8"}).trim();
 await page.goto(link);await page.getByRole("button",{name:"Verify your email",exact:true}).click();await expect(page.getByText("Your email is verified. You can sign in.")).toBeVisible();
 await page.goto("/login");await page.getByLabel("Email",{exact:true}).fill(email);await page.getByLabel("Password",{exact:true}).fill(password);await page.getByRole("button",{name:"Sign in",exact:true}).click();await expect(page).toHaveURL(/\/projects$/);
}
export async function createMovie(page:Page,title:string) {
 await page.goto("/projects/new");
 await page.getByLabel("Title",{exact:true}).fill(title);
 await page.getByLabel("Description",{exact:true}).fill("Characters in a quiet forest");
 await page.getByLabel("Duration in seconds",{exact:true}).fill("90");
 await page.getByLabel("Language",{exact:true}).fill("English");
 await page.getByLabel("Video type",{exact:true}).selectOption("mixed");
 await page.getByLabel("Reference image",{exact:true}).setInputFiles(resolve(process.cwd(),"../tests/fixtures/reference.png"));
 await page.getByRole("button",{name:"Create project",exact:true}).click();
 await expect(page).toHaveURL(/\/projects\/[a-f0-9-]+$/);
 await expect(page.getByRole("img",{name:"Project reference"})).toBeVisible();
 return page.url();
}

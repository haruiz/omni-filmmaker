import { test, expect } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { resolve } from "node:path";

for (const count of [1, 10]) test(`plays ${count} chunks and a full movie through private range routes on mobile`, async ({ page }) => {
  const email=`timeline-${Date.now()}@example.com`, password="a long timeline test password";
  await page.goto("/register");
  await page.getByLabel("Email",{exact:true}).fill(email); await page.getByLabel("Password",{exact:true}).fill(password);
  await page.getByRole("button",{name:"Create your account"}).click();
  await expect(page.getByText("If eligible, check your email for the next step.")).toBeVisible();
  const root=resolve(process.cwd(),"..");
  const python=resolve(root,".venv/bin/python");
  const link=execFileSync(python,[resolve(root,"tests/e2e_support.py"),email],{env:process.env,cwd:root,encoding:"utf8"}).trim();
  await page.goto(link); await page.getByRole("button",{name:"Verify your email",exact:true}).click();
  await expect(page.getByText("Your email is verified. You can sign in.")).toBeVisible();
  const fixture=JSON.parse(execFileSync(python,[resolve(root,"tests/production_e2e_seed.py"),email,String(count)],{env:process.env,cwd:root,encoding:"utf8"}));
  await page.goto("/login"); await page.getByLabel("Email",{exact:true}).fill(email); await page.getByLabel("Password",{exact:true}).fill(password);
  await page.getByRole("button",{name:"Sign in",exact:true}).click(); await expect(page).toHaveURL(/\/projects$/);
  await page.goto(`/projects/${fixture.project}/timeline`);
  await expect(page.getByRole("heading",{name:"Video timeline",exact:true})).toBeVisible();
  const player=page.locator("video");
  await expect(player).toHaveCount(1);
  await expect.poll(()=>player.evaluate(v=>(v as HTMLVideoElement).readyState)).toBeGreaterThan(0);
  await page.getByRole("button",{name:new RegExp(`^Chunk ${count}\\b`)}).click();
  await expect.poll(()=>player.evaluate(v=>(v as HTMLVideoElement).currentTime)).toBeGreaterThan(0.1);
  await page.getByRole("button",{name:"Play full movie"}).click();
  await expect.poll(()=>player.evaluate(v=>(v as HTMLVideoElement).currentTime)).toBeGreaterThan(Math.min(1.2, count * 0.5));
  const source=await player.getAttribute("src");
  const response=await page.request.get(source!,{headers:{Range:"bytes=0-99"}});
  expect(response.status()).toBe(206); expect((await response.body()).length).toBe(100);
  expect(response.headers()["cache-control"]).toContain("no-store");
  await page.setViewportSize({width:390,height:844});
  await expect(page.getByRole("button",{name:/^Chunk 1\b/})).toBeVisible();
  await page.getByRole("button",{name:/^Chunk 1\b/}).focus();
  await page.keyboard.press("Enter");
  await expect.poll(()=>player.evaluate(v=>(v as HTMLVideoElement).currentTime)).toBeGreaterThan(0.1);
  await page.getByRole("button",{name:"Play full movie"}).click();
  await expect.poll(()=>player.evaluate(v=>(v as HTMLVideoElement).readyState)).toBeGreaterThan(0);
  await page.getByRole("slider",{name:"Playback position"}).press("End");
  await expect.poll(()=>player.evaluate(v=>(v as HTMLVideoElement).currentTime)).toBeGreaterThan(count-0.2);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.screenshot({path:`/private/tmp/omni-production-timeline-${count}-mobile.png`,fullPage:true});
  if (count === 1) {
    await page.getByRole("link",{name:"All projects",exact:true}).last().click();
    await expect(page).toHaveURL(/\/projects$/);
  } else {
    await page.getByRole("button",{name:"Sign out",exact:true}).click();
    await expect(page).toHaveURL(/\/login/);
    expect((await page.request.get(source!)).status()).toBe(401);
  }
  await expect(page.locator("video")).toHaveCount(0);
});

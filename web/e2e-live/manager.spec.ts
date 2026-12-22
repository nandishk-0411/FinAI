import { expect, test } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

/** Step 12 on its own: what the manager sees about a journey that has just run. */
test("manager sees the real agent activity", async ({ page }) => {
  const OUT = process.env.LIVE_OUT!;
  await page.goto("/#/signin/manager");
  await page.getByLabel("Email").fill("manager@kycbot.test");
  await page.getByLabel("Password", { exact: true }).fill(process.env.LIVE_PASSWORD!);
  await page.getByRole("button", { name: /^Sign In/ }).click();
  await expect(page.getByRole("heading", { name: "AI operations" })).toBeVisible();
  await page.waitForTimeout(4000);
  fs.appendFileSync(path.join(OUT, "notes.md"), `\n### manager overview\n${await page.locator("main").innerText()}\n`);
  await page.screenshot({ path: path.join(OUT, "8-manager-overview.png"), fullPage: true });
  await page.getByRole("tab", { name: /^Workflow/ }).click();
  await page.waitForTimeout(3000);
  fs.appendFileSync(path.join(OUT, "notes.md"), `\n### manager workflow\n${await page.locator("main").innerText()}\n`);
  await page.screenshot({ path: path.join(OUT, "9-manager-workflow.png"), fullPage: true });
});

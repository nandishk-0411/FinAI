import { expect, test, type Browser, type Page } from "@playwright/test";
import path from "node:path";

const PW = process.env.E2E_PASSWORD || "E2e-Passw0rd!x";
const OWNER = { name: "Asha Verma", email: "asha.e2e@example.com", org: "Lakeshore Sample Traders" };
const OFFICER = { name: "Meera Rao", email: "meera.e2e@example.com", branch: "North Branch" };
const file = (n: string) => path.join(process.cwd(), "e2e", "files", n);
const state: { code?: string; caseId?: string } = {};

async function fresh(browser: Browser, viewport = { width: 1280, height: 900 }) {
  const ctx = await browser.newContext({ viewport });
  return { ctx, page: await ctx.newPage() };
}
async function signIn(page: Page, role: string, email: string, password = PW) {
  await page.goto(`/#/signin/${role}`);
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: /^Sign In/ }).click();
}
async function signUp(page: Page, role: "owner" | "officer", who: { name: string; email: string }, org: string, code?: string) {
  await page.goto(`/#/signup/${role}`);
  await page.getByLabel("Full name").fill(who.name);
  await page.getByLabel("Email").fill(who.email);
  await page.getByLabel("Password", { exact: true }).fill(PW);
  await page.getByLabel(role === "officer" ? "Branch" : "Business name").fill(org);
  if (code) await page.getByLabel("Officer invite code").fill(code);
  await page.getByRole("button", { name: /^Create Account/ }).click();
}
// Originals open only for an explicitly assigned officer: a manager assigns the case, as in real use.
async function assignCaseToOfficer(browser: Browser, caseId: string, officerEmail: string) {
  const ctx = await browser.newContext();
  const login = async (email: string) => {
    const r = await ctx.request.post("/api/auth/login", { data: { email, password: PW } });
    expect(r.ok()).toBe(true);
    return { Authorization: `Bearer ${(await r.json()).token}` };
  };
  const officer = await login(officerEmail);
  const id = (await (await ctx.request.get("/api/auth/profile", { headers: officer })).json()).id;
  const r = await ctx.request.post(`/api/manager/applications/${caseId}/assign`, {
    headers: await login("manager@kycbot.test"),
    data: { officer_id: id },
  });
  expect(r.ok()).toBe(true);
  await ctx.close();
}
const noSideScroll = async (page: Page) =>
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);

test("landing page leads to every portal and to sign-up", async ({ browser }) => {
  const { ctx, page } = await fresh(browser);
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(/Every small business has a story/);
  await page.getByRole("navigation", { name: "Page sections" }).getByRole("button", { name: "Investigator" }).click();
  await expect.poll(() => page.locator("#investigator").evaluate((e) => Math.abs(Math.round(e.getBoundingClientRect().top)))).toBeLessThan(3);
  await noSideScroll(page);
  // The workflow rail jumps to a stage and the figure follows.
  await page.getByRole("button", { name: /^Execute\./ }).click();
  await expect(page.getByRole("button", { name: /^Execute\./ })).toHaveAttribute("aria-current", "step");
  await expect(page.locator(".a-stage").nth(4)).toHaveCSS("opacity", "1");
  await expect(page.locator(".a-stage").nth(1)).toBeHidden();
  for (const [name, role] of [["Business Owner", "owner"], ["KYC Officer", "officer"], ["Manager", "manager"]]) {
    await page.goto("/#/");
    await page.getByRole("button", { name: "Login", exact: true }).click();
    await page.getByRole("button", { name: `${name} portal sign in` }).click();
    await expect(page).toHaveURL(new RegExp(`#/signin/${role}`));
  }
  await page.goto("/#/");
  await page.getByRole("button", { name: /Get Started/ }).first().click();
  await expect(page).toHaveURL(/#\/signup\/owner/);
  await ctx.close();
});

test.describe.serial("persistent KYCBOT workflow", () => {
  test("wrong credentials are refused and do not sign in", async ({ browser }) => {
    const { ctx, page } = await fresh(browser);
    await signIn(page, "owner", "nobody@example.com", "Wrong-Passw0rd!x");
    await expect(page.getByRole("alert").filter({ hasText: "Invalid email or password" })).toBeVisible();
    await expect(page).toHaveURL(/#\/signin\/owner/);
    await ctx.close();
  });

  test("manager issues a single-use officer invite", async ({ browser }) => {
    const { ctx, page } = await fresh(browser);
    await signIn(page, "manager", "manager@kycbot.test");
    await expect(page).toHaveURL(/#\/console/);
    await page.getByLabel("Branch").fill(OFFICER.branch);
    await page.getByLabel("Access level").selectOption("credit_officer"); // only this level can sign off
    await page.getByRole("button", { name: "Generate code" }).click();
    const code = (await page.getByText(/PD-[0-9A-F]{10}/).first().textContent())!.match(/PD-[0-9A-F]{10}/)![0];
    state.code = code;
    await ctx.close();
  });

  test("officer creates an account with the invite; it cannot be reused", async ({ browser }) => {
    const { ctx, page } = await fresh(browser);
    await signUp(page, "officer", { ...OFFICER }, OFFICER.branch, state.code);
    await expect(page).toHaveURL(/#\/inbox/);
    await ctx.close();
    const again = await fresh(browser);
    await signUp(again.page, "officer", { name: "Second Person", email: "second.e2e@example.com" }, "North", state.code);
    await expect(again.page.getByRole("alert").filter({ hasText: /valid invite code/i })).toBeVisible();
    await again.ctx.close();
  });

  test("owner signs up separately, creates an application and uploads PDF, image and text", async ({ browser }) => {
    const { ctx, page } = await fresh(browser);
    await signUp(page, "owner", OWNER, OWNER.org);
    await expect(page).toHaveURL(/#\/files/);
    await page.getByRole("button", { name: /Start$/ }).click();
    await expect(page).toHaveURL(/#\/files\/APP-/);
    state.caseId = page.url().split("/").pop()!;
    // a script disguised as a document never reaches the server; a fake PDF is refused by it
    await page.locator('input[type=file]').setInputFiles({ name: "evil.exe", mimeType: "application/octet-stream", buffer: Buffer.from("MZ") });
    await expect(page.getByText("Please use a PDF, PNG, JPG or text file.")).toBeVisible();
    await page.getByRole("button", { name: "Dismiss" }).click();
    await page.locator('input[type=file]').setInputFiles({ name: "fake.pdf", mimeType: "application/pdf", buffer: Buffer.from("not really a pdf") });
    await expect(page.getByText(/Not saved:/)).toBeVisible();
    await page.getByRole("button", { name: "Dismiss" }).click();
    await page.locator('input[type=file]').setInputFiles([file("invoice.txt"), file("deed.txt"), file("scan.png"), file("licence.pdf")]);
    const list = page.getByRole("list", { name: "Your files and their progress" });
    await expect(list.getByText("invoice.txt")).toBeVisible({ timeout: 60_000 });
    await expect(list.getByText("Ready for the bank team").first()).toBeVisible({ timeout: 60_000 });
    // the same file again is refused
    await page.locator('input[type=file]').setInputFiles(file("deed.txt"));
    await expect(page.getByText(/already in this application/)).toBeVisible();
    await ctx.close();
  });

  test("progress, URL and session survive reload, Back and Forward", async ({ browser }) => {
    const { ctx, page } = await fresh(browser);
    await signIn(page, "owner", OWNER.email);
    await expect(page).toHaveURL(/#\/files$/);
    await page.locator(".case-card").getByRole("button", { name: /Open/ }).first().click();
    await expect(page).toHaveURL(new RegExp(`#/files/${state.caseId}$`));
    const list = page.getByRole("list", { name: "Your files and their progress" });
    await expect(list.getByText("deed.txt")).toBeVisible();
    await page.reload();
    await expect(page).toHaveURL(new RegExp(`#/files/${state.caseId}$`));
    await expect(list.getByText("Ready for the bank team").first()).toBeVisible();
    await expect(list.getByText("Needs attention")).toBeVisible(); // the smudged invoice really was unclear
    await expect(page.getByRole("list", { name: "Case timeline" })).toBeVisible();
    await page.getByRole("button", { name: /All files/ }).click();
    await expect(page).toHaveURL(/#\/files$/);
    await page.goBack();
    await expect(page).toHaveURL(new RegExp(`#/files/${state.caseId}$`));
    await page.goForward();
    await expect(page).toHaveURL(/#\/files$/);
    // Back never lands on the front door while signed in
    for (let i = 0; i < 2; i++) {
      await page.goBack();
      await expect(page).toHaveURL(/#\/files/);
      await expect(page).not.toHaveURL(/#\/$/);
    }
    // deep link to the officer's area: stays in the owner's portal
    await page.goto("/#/inbox");
    await expect(page).toHaveURL(/#\/files/);
    await expect(page.getByRole("status").filter({ hasText: "not available for your account" })).toBeVisible();
    await ctx.close();
  });

  test("officer sees the case, client and enterprise, opens originals and a citation, asks and decides", async ({ browser }) => {
    await assignCaseToOfficer(browser, state.caseId!, OFFICER.email);
    const { ctx, page } = await fresh(browser);
    await signIn(page, "officer", OFFICER.email);
    await expect(page).toHaveURL(/#\/inbox/);
    await page.getByRole("button", { name: /Open case/ }).first().click();
    await expect(page).toHaveURL(new RegExp(`#/inbox/${state.caseId}$`));
    const strip = page.getByRole("region", { name: "Client and case" });
    await expect(strip.getByText(OWNER.name)).toBeVisible();
    await expect(strip.getByText(OWNER.org).first()).toBeVisible();
    await expect(strip.getByText(state.caseId!)).toBeVisible();
    // survives reload with the same case open
    await page.reload();
    await expect(page.getByRole("region", { name: "Client and case" })).toBeVisible();
    // original files: text, image and pdf
    const files = page.getByRole("list", { name: "Files on this case" });
    await files.getByRole("listitem").filter({ hasText: "deed.txt" }).getByRole("button", { name: "Open" }).click();
    await expect(page.getByRole("region", { name: "File text" })).toContainText("Firm Name: Lakeshore Sample Traders");
    await files.getByRole("listitem").filter({ hasText: "scan.png" }).getByRole("button", { name: "Open" }).click();
    await expect(page.getByRole("img", { name: /Scan of scan.png/ })).toBeVisible();
    await files.getByRole("listitem").filter({ hasText: "licence.pdf" }).getByRole("button", { name: "Open" }).click();
    await expect(page.locator("iframe.viewer-frame")).toBeVisible();
    // a citation opens the real file at the cited line
    await page.getByRole("tab", { name: "Paper Review" }).click();
    await page.getByRole("button", { name: "Open original" }).first().click();
    await expect(page.locator(".viewer-text .cited")).toBeVisible();
    // clarification: draft, edit, send
    await page.getByRole("tab", { name: "Case Chat & Draft Replies" }).click();
    await page.getByLabel("Ask about this case").fill("What should the owner send next?");
    await page.getByRole("button", { name: "Ask the case" }).click();
    await page.getByLabel("Edit draft reply").fill("Please upload a clearer copy of the invoice.");
    await page.getByRole("button", { name: /Send to Owner/ }).click();
    // decision needs a reason
    await page.getByRole("tab", { name: /Sign-Off/ }).click();
    await page.getByLabel("Your reason").fill("short");
    await expect(page.getByRole("button", { name: "Sign Off Decision" })).toBeDisabled(); // a reason is mandatory
    await page.getByLabel("Your reason").fill("Invoice number is unreadable on the copy.");
    await expect(page.getByRole("button", { name: "Sign Off Decision" })).toBeEnabled();
    await page.getByRole("button", { name: "Sign Off Decision" }).click();
    await expect(page.getByText("Decision signed off and written to the permanent history.")).toBeVisible();
    await ctx.close();
  });

  test("a refused original shows a clear message and is never re-requested on its own", async ({ browser }) => {
    const { ctx, page } = await fresh(browser);
    await signIn(page, "officer", OFFICER.email);
    await page.getByRole("button", { name: /Open case/ }).first().click();
    let opens = 0, saves = 0;
    await page.route("**/api/officer/applications/*/documents/*/content", async (route) => {
      opens++; // every request the browser sends reaches the server and is audited there
      await new Promise((r) => setTimeout(r, 700)); // slow enough that the extra clicks land while it is in flight
      await route.fulfill({ status: 403, contentType: "application/json", body: JSON.stringify({ detail: "Original files open only for the officer assigned to this case." }) });
    });
    const files = page.getByRole("list", { name: "Files on this case" });
    const deed = files.getByRole("listitem").filter({ hasText: "deed.txt" });
    await deed.getByRole("button", { name: "Open" }).dblclick(); // a double click is one request
    await deed.getByRole("button", { name: "Open" }).click({ force: true });
    await expect(page.getByRole("alert").filter({ hasText: "Access denied" })).toBeVisible();
    await expect(page.getByRole("alert").filter({ hasText: "Access denied" })).toContainText("assigned to this case");
    await page.waitForTimeout(3000); // no automatic retry, no polling loop
    expect(opens).toBe(1); // three clicks, one request, never a stream
    const before = opens;
    await page.waitForTimeout(3000);
    expect(opens).toBe(before);
    await page.getByRole("button", { name: "Try again" }).click(); // an explicit retry is allowed (and audited)
    await expect.poll(() => opens).toBe(before + 1);
    page.on("request", (r) => { if (/documents\/.*\/content/.test(r.url())) saves++; });
    const dl = page.getByRole("button", { name: "Download deed.txt" });
    await dl.dblclick({ force: true });
    await page.waitForTimeout(1500);
    expect(saves).toBe(1); // repeated Download clicks make one request
    await ctx.close();
  });

  test("owner sees only the sent reply and the decision in plain words", async ({ browser }) => {
    const { ctx, page } = await fresh(browser);
    await signIn(page, "owner", OWNER.email);
    await expect(page).toHaveURL(/#\/files$/);
    await page.goto(`/#/files/${state.caseId}`); // a pasted deep link
    await expect(page.getByRole("list", { name: "Your files and their progress" })).toBeVisible();
    await expect(page.getByRole("status", { name: "Decision" })).toBeVisible();
    await expect(page.getByText("Please upload a clearer copy of the invoice.")).toBeVisible();
    await expect(page.getByText("What should the owner send next?")).toHaveCount(0);
    const text = (await page.locator("main").textContent())!.toLowerCase();
    for (const w of ["hard_fail", "soft_flag", "score", "injection", "unreadable on the copy"]) expect(text).not.toContain(w);
    await ctx.close();
  });

  test("an expired session returns to the front door; sign out ends it everywhere", async ({ browser }) => {
    const { ctx, page } = await fresh(browser);
    await signIn(page, "owner", OWNER.email);
    await expect(page).toHaveURL(/#\/files/);
    await ctx.clearCookies(); // the refresh cookie is gone: the next call cannot renew
    await page.evaluate(() => fetch("/api/auth/profile", { headers: { Authorization: "Bearer stale" } }));
    await page.reload();
    await expect(page.getByRole("button", { name: "Login" })).toBeVisible();
    await expect(page).toHaveURL(/#\/$/);
    await ctx.close();
    const b = await fresh(browser);
    await signIn(b.page, "owner", OWNER.email);
    await expect(b.page).toHaveURL(/#\/files/);
    await b.page.getByRole("button", { name: "Sign Out" }).first().click();
    await expect(b.page).toHaveURL(/#\/$/);
    await b.page.goto("/#/files");
    await expect(b.page).toHaveURL(/#\/$/);
    await b.ctx.close();
  });

  for (const [label, viewport] of [["390px mobile", { width: 390, height: 844 }], ["1280px desktop", { width: 1280, height: 900 }]] as const) {
    test(`owner dashboard fits ${label}`, async ({ browser }) => {
      const { ctx, page } = await fresh(browser, viewport);
      await signIn(page, "owner", OWNER.email);
      await expect(page.getByText("My Business Files").first()).toBeVisible();
      await noSideScroll(page);
      await page.locator(".case-card").getByRole("button", { name: /Open/ }).first().click();
      await expect(page.getByRole("list", { name: "Your files and their progress" })).toBeVisible();
      await noSideScroll(page);
      await ctx.close();
    });
  }
  for (const [label, viewport] of [["390px mobile", { width: 390, height: 844 }], ["768px tablet", { width: 768, height: 1024 }], ["1280px desktop", { width: 1280, height: 900 }]] as const) {
    test(`homepage navigation stays on screen and reaches each portal (${label})`, async ({ browser }) => {
      const { ctx, page } = await fresh(browser, viewport);
      await page.goto("/");
      const login = page.getByRole("button", { name: "Login" });
      const nav = page.getByRole("navigation", { name: "Sign in to a portal" });
      await expect(login).toBeVisible();
      await page.mouse.wheel(0, 3000);
      await page.waitForTimeout(600);
      await expect(login).toBeInViewport();
      await noSideScroll(page);
      await login.click();
      for (const b of await nav.getByRole("button").all()) {
        if (await b.isVisible()) expect((await b.boundingBox())!.height).toBeGreaterThanOrEqual(40); // touch-sized
      }
      for (const [role, label] of [["owner", "Business Owner"], ["officer", "Officer"], ["manager", "Manager"]]) {
        if (!(await nav.isVisible())) await login.click();
        await page.getByRole("button", { name: `${label} portal sign in` }).click();
        await expect(page).toHaveURL(new RegExp(`#/signin/${role}`));
        await page.goBack(); // in-app navigation: no reload, so no extra session probe against the per-IP cap
        await expect(login).toBeVisible();
      }
      await ctx.close();
    });
  }
});

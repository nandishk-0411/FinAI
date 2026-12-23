import { expect, test, type Browser, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

/** Full synthetic scenario on the real FastAPI backend and the real durable-job worker (sample AI mode):
 *  owner applies and uploads, the pipeline reads and assigns, the officer reviews masked copies and asks the
 *  copilot, the owner replaces exactly one file, the officer decides, the manager watches and overrides. */
const PW = process.env.E2E_PASSWORD || "E2e-Passw0rd!x";
const OWNER = { name: "Dev Malhotra", email: "dev.agentic@example.com", org: "Harbour Sample Foods" };
const OFFICER = { name: "Ravi Nair", email: "ravi.agentic@example.com", branch: "Harbour Branch" };
const file = (n: string) => path.join(process.cwd(), "e2e", "files", n);
const SHOTS = process.env.E2E_SHOTS === "1" ? path.join(process.cwd(), "..", "docs", "screenshots") : "";
const state: { code?: string; appId?: string; app2?: string } = {};
/** E2E_PARSER=docling runs the same scenario on image-only scans read by the real Docling/OCR worker. */
const DOCLING = process.env.E2E_PARSER === "docling";
const INV = DOCLING ? "invoice_scan.png" : "invoice.txt";
const CLEAR = DOCLING ? "invoice_clear_scan.png" : "invoice_clear.txt";
const DEED = DOCLING ? "deed_scan.pdf" : "deed.txt";
const READ = DOCLING ? 240_000 : 60_000; // background reading; a cold Docling start alone takes 30 s or more
const DESKTOP = { width: 1440, height: 900 };
const MOBILE = { width: 390, height: 844 };

async function fresh(browser: Browser, viewport: { width: number; height: number } = DESKTOP) {
  const ctx = await browser.newContext({ viewport });
  return { ctx, page: await ctx.newPage() };
}
async function signIn(page: Page, role: string, email: string) {
  await page.goto(`/#/signin/${role}`);
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(PW);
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
async function shot(page: Page, name: string) {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  const vp = page.viewportSize()!;
  if (vp.width > 600) { // desktop: grow the window to the page so the sticky sidebar and top bar sit where they belong
    const h = await page.evaluate(() => document.documentElement.scrollHeight);
    await page.setViewportSize({ width: vp.width, height: Math.min(Math.max(h, vp.height), 2600) });
    await page.waitForTimeout(150);
    await page.screenshot({ path: path.join(SHOTS, `${name}.png`) });
    await page.setViewportSize(vp);
  } else await page.screenshot({ path: path.join(SHOTS, `${name}.png`), fullPage: true });
}
/** Deterministic ownership for the scenario: the manager moves the case to this officer through the real override API. */
async function assignTo(browser: Browser, appId: string, officerEmail: string) {
  const ctx = await browser.newContext();
  const login = async (email: string) => {
    const r = await ctx.request.post("/api/auth/login", { data: { email, password: PW } });
    expect(r.ok()).toBe(true);
    return { Authorization: `Bearer ${(await r.json()).token}` };
  };
  const id = (await (await ctx.request.get("/api/auth/profile", { headers: await login(officerEmail) })).json()).id;
  const r = await ctx.request.post(`/api/manager/ops/applications/${appId}/reassign`, { headers: await login("manager@kycbot.test"), data: { officer_id: id, reason: "Scenario setup: route to the invited officer." } });
  expect([200, 409]).toContain(r.status()); // 409 = already theirs
  await ctx.close();
}

test.describe.serial("agentic KYC scenario", () => {
  if (DOCLING) test.describe.configure({ timeout: 900_000 });
  test("manager invites an officer, who signs up and sees an honest empty inbox", async ({ browser }) => {
    const m = await fresh(browser);
    await signIn(m.page, "manager", "manager@kycbot.test");
    await expect(m.page).toHaveURL(/#\/console/);
    await m.page.getByRole("tab", { name: "Officers & access" }).click();
    await m.page.getByLabel("Branch").fill(OFFICER.branch);
    await m.page.getByRole("button", { name: "Generate code" }).click();
    state.code = (await m.page.getByRole("status").filter({ hasText: "New code" }).textContent())!.match(/PD-[0-9A-F]{10}/)![0];
    await m.ctx.close();
    const o = await fresh(browser);
    await signUp(o.page, "officer", OFFICER, OFFICER.branch, state.code);
    await expect(o.page).toHaveURL(/#\/inbox/);
    await expect(o.page.getByRole("heading", { name: "Your cases" })).toBeVisible();
    await expect(o.page.getByText("Nothing waiting for review")).toBeVisible();
    await o.ctx.close();
  });

  test("owner applies, uploads documents and sees the real stage and an assigned officer", async ({ browser }) => {
    const { ctx, page } = await fresh(browser);
    await signUp(page, "owner", OWNER, OWNER.org);
    await expect(page).toHaveURL(/#\/files/);
    await expect(page.getByText("No applications yet")).toBeVisible();
    await page.getByRole("button", { name: "Start application" }).click();
    await expect(page).toHaveURL(/#\/files\/APP-/);
    state.appId = page.url().split("/").pop()!;
    await expect(page.getByText("No documents yet")).toBeVisible();
    await expect(page.getByText("Officer being assigned")).toBeVisible();
    const timings: number[] = [];
    page.on("requestfinished", (r) => {
      if (r.method() === "POST" && /\/documents$/.test(new URL(r.url()).pathname)) timings.push(r.timing().responseEnd);
    });
    await page.getByLabel("Choose documents to upload").setInputFiles([file(INV), file(DEED)]);
    await expect.poll(() => timings.length, { timeout: 30_000 }).toBe(2);
    console.log(`upload responses (ms): ${timings.map(Math.round).join(", ")}`);
    expect(Math.max(...timings)).toBeLessThan(5_000); // the file is stored and queued; reading happens later
    const docs = page.getByRole("list", { name: "Your documents" });
    await expect(docs.getByText(INV)).toBeVisible({ timeout: READ });
    // the stage comes from the server, and each document says what the check found, in plain words
    await expect(docs.getByText("Readable and consistent")).toBeVisible({ timeout: READ });
    await expect(docs.getByText("Needs a clearer copy")).toBeVisible();
    await expect(docs.getByText(/hard to read/i)).toBeVisible();
    await expect(page.getByText("Not yet verified against an official source.").first()).toBeVisible();
    await expect(page.getByRole("list", { name: "Processing stages" }).getByRole("listitem")).toHaveCount(8);
    await expect(page.getByText(/^Officer (R\. Nair|Demo)$/)).toBeVisible({ timeout: READ });
    await expect(page.getByRole("heading", { name: "Decision" })).toBeVisible();
    await expect(page.getByText("Not decided yet")).toBeVisible();
    await expect(page.getByText(/not a KYC decision/i).first()).toBeVisible();
    // progress summary carries an honest label, not an AI claim
    await expect(page.getByText("Automated summary").first()).toBeVisible();
    await shot(page, "owner-application-desktop");
    // a second, still-open application for the manager override at the end
    await page.getByRole("button", { name: /All applications/ }).click();
    await page.getByLabel("Business name").fill("Harbour Sample Spices");
    await page.getByRole("button", { name: "Start application" }).click();
    await expect(page).toHaveURL(/#\/files\/APP-/);
    state.app2 = page.url().split("/").pop()!;
    await page.getByLabel("Choose documents to upload").setInputFiles(file(DEED));
    await expect(page.getByRole("list", { name: "Your documents" }).getByText(DEED)).toBeVisible({ timeout: READ });
    await page.getByRole("button", { name: /All applications/ }).click();
    await expect(page.getByRole("list", { name: "Your applications" }).getByRole("listitem")).toHaveCount(2);
    await shot(page, "owner-list-desktop");
    await ctx.close();
  });

  test("officer sees masked documents and AI findings, asks the copilot and sends a precise replacement request", async ({ browser }) => {
    await assignTo(browser, state.appId!, OFFICER.email);
    const { ctx, page } = await fresh(browser);
    await signIn(page, "officer", OFFICER.email);
    await expect(page).toHaveURL(/#\/inbox/);
    await expect(page.getByRole("group", { name: "Workload" }).or(page.getByLabel("Workload")).first()).toBeVisible();
    await shot(page, "officer-inbox-desktop");
    await page.getByRole("button", { name: `Open case ${state.appId}` }).click();
    await expect(page.getByRole("heading", { name: OWNER.org })).toBeVisible();
    // AI case brief with an honest mode label
    await expect(page.getByRole("heading", { name: "AI case brief" })).toBeVisible();
    await expect(page.getByText(/Sample mode/).first()).toBeVisible();
    await expect(page.getByText(/does not approve|not a decision|Human review required/i).first()).toBeVisible();
    // document-level findings and the masked viewer
    await page.getByRole("tab", { name: /^Documents/ }).click();
    await expect(page.getByText("Quantity x rate is 50000, but the total reads 51000.")).toBeVisible();
    await page.getByRole("button", { name: `View masked copy of ${INV}` }).click();
    const viewer = page.getByRole("region", { name: /^Masked copy of/ });
    if (DOCLING) await expect(viewer.getByRole("img", { name: `Masked scan of ${INV}` })).toBeVisible({ timeout: 180_000 });
    else await expect(page.getByRole("region", { name: "Masked text" })).toContainText("Invoice No", { timeout: 30_000 });
    await expect(page.getByText(/original is not shown here/i)).toBeVisible();
    if (!DOCLING) await shot(page, "officer-case-desktop");
    else await shot(page, "docling-officer-case");
    // every specialist has its own section, and exact rules stay apart from AI
    await page.getByRole("tab", { name: /^Smart Checker/ }).click();
    const rules = page.getByRole("tabpanel");
    await expect(rules).toContainText("Non-AI");
    await expect(rules.getByText("Quantity x rate is 50000, but the total reads 51000.").first()).toBeVisible();
    await expect(rules).toContainText("No authorised verification source is connected");
    await page.getByRole("tab", { name: /^Investigator/ }).click();
    await expect(page.getByRole("heading", { name: "The Investigator" })).toBeVisible();
    await page.getByRole("tab", { name: /^Case Partner/ }).click();
    await expect(page.getByRole("heading", { name: "The Case Partner" })).toBeVisible();
    await expect(page.getByText("This is the first visit on record for this business.")).toBeVisible();
    await expect(page.getByText(/Earlier visits are history, not current evidence/)).toBeVisible();
    await page.getByRole("tab", { name: /^Safety/ }).click();
    await expect(page.getByRole("heading", { name: "Safety and activity" })).toBeVisible();
    await page.getByRole("tab", { name: /^Decision/ }).click();
    await expect(page.getByText("This case cannot be approved yet")).toBeVisible();
    await page.getByRole("radio", { name: /^Approve/ }).check();
    await expect(page.getByRole("button", { name: "Record decision" })).toBeDisabled();
    // copilot: a case question, cited evidence chips that jump to the document and page
    const q = page.getByLabel("Ask about this case");
    await q.fill("Which documents disagree on the PAN?");
    await page.getByRole("button", { name: "Ask the copilot" }).click();
    const log = page.getByRole("log", { name: "Copilot conversation" });
    await expect(log.getByText(/Open findings/)).toBeVisible({ timeout: 30_000 });
    await expect(log.getByText(/Automated summary|Sample mode|AI model|AI unavailable/).first()).toBeVisible();
    await expect(log.getByText("Which documents disagree on the PAN?")).toHaveCount(1); // not shown twice once it is saved
    const chip = log.getByRole("button", { name: /^Open evidence/ }).first();
    await expect(chip).toBeVisible();
    await chip.click();
    await expect(page.getByRole("region", { name: /^Masked copy of/ })).toBeVisible({ timeout: 180_000 });
    await expect(page.getByText(/Masked copy: /).first()).toBeVisible();
    // the officer edits the generated draft into a precise replacement request and sends it
    await page.getByRole("tab", { name: /^Communication/ }).click();
    await page.getByLabel("Edit draft reply").first().fill(`Please upload a clear typed copy of ${INV}: the total does not match quantity x rate.`);
    await page.getByRole("button", { name: /Send to owner/ }).first().click();
    await expect(page.getByText("Sent to the owner.")).toBeVisible();
    // the report downloads as a file through the signed-in request
    await page.getByRole("button", { name: "Case report" }).click();
    const [file_] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Download file" }).click()]);
    expect(file_.suggestedFilename()).toBe(`KYCBOT-report-${state.appId}.html`);
    expect(fs.readFileSync(await file_.path(), "utf8")).toContain(OWNER.org);
    await page.keyboard.press("Escape");
    // a value the file itself states was not misread: the correction is recorded and the check still stands
    if (!DOCLING) {
      await page.getByRole("tab", { name: /^Documents/ }).click();
      await page.getByRole("button", { name: `View masked copy of ${INV}` }).click();
      await page.getByRole("region", { name: "Values the Reader extracted" }).getByRole("button", { name: /^Total/ }).click();
      await page.getByText("Correct “Total”").click();
      await page.getByLabel("What the document says").fill("50000");
      await page.getByLabel(/^Why the reading is wrong/).fill("Comparing with quantity x rate.");
      await page.getByRole("button", { name: "Save correction" }).click();
      await expect(page.getByText(/not a misreading, so the checks still use it/)).toBeVisible();
      await page.getByRole("tab", { name: /^Evidence/ }).click();
      await expect(page.getByRole("list", { name: "Corrections" })).toContainText("50000");
      await page.getByRole("tab", { name: /^Decision/ }).click();
      await expect(page.getByText("This case cannot be approved yet")).toBeVisible();
    }
    // moving to a case that cannot be opened never leaves the previous business on screen
    await page.goto("/#/inbox/APP-none");
    await expect(page.getByText(/Unknown case/)).toBeVisible();
    await expect(page.getByText(OWNER.org)).toHaveCount(0);
    await ctx.close();
  });

  test("owner reads the request, replaces only that file, and it is reprocessed", async ({ browser }) => {
    const { ctx, page } = await fresh(browser);
    await signIn(page, "owner", OWNER.email);
    await expect(page).toHaveURL(/#\/files$/);
    await page.goto(`/#/files/${state.appId}`);
    await expect(page.getByRole("list", { name: "Outstanding requirements" }).getByText(new RegExp(INV.replace(".", "\\.")))).toBeVisible();
    await expect(page.getByText(`Please upload a clear typed copy of ${INV}`)).toBeVisible();
    // notifications reach the owner
    await page.getByRole("button", { name: /^Notifications/ }).click();
    await expect(page.getByRole("dialog", { name: "Notifications" }).getByText(/KYC officer/).first()).toBeVisible();
    await page.keyboard.press("Escape");
    const writes: string[] = [];
    page.on("request", (r) => { if (r.method() === "POST" && /\/documents/.test(r.url())) writes.push(new URL(r.url()).pathname); });
    await page.getByLabel(`Choose a replacement for ${INV}`).setInputFiles(file(CLEAR));
    await expect(page.getByText(`Only ${INV} was replaced`, { exact: false })).toBeVisible({ timeout: 30_000 });
    const docs = page.getByRole("list", { name: "Your documents" });
    const row = docs.getByRole("listitem").filter({ hasText: CLEAR });
    await expect(row.getByText("Readable and consistent")).toBeVisible({ timeout: READ });
    await expect(row.getByText("Version history (2)")).toBeVisible();
    // exactly one replacement went to the server, for that one document; nothing else was uploaded
    expect(writes.filter((p) => /\/replace$/.test(p))).toHaveLength(1);
    expect(writes.filter((p) => !/\/replace$/.test(p))).toHaveLength(0);
    // the other document is untouched (still version 1, no history)
    const deed = docs.getByRole("listitem").filter({ hasText: DEED });
    await expect(deed.getByText(/version 1/)).toBeVisible();
    await expect(deed.getByText(/Version history/)).toHaveCount(0);
    await expect(page.getByText(new RegExp(`${INV} was replaced .* by ${CLEAR}`))).toBeVisible();
    await ctx.close();
  });

  test("officer sees the new version and records the final decision; the owner sees the summary", async ({ browser }) => {
    const o = await fresh(browser);
    await signIn(o.page, "officer", OFFICER.email);
    await expect(o.page).toHaveURL(/#\/inbox$/);
    await o.page.goto(`/#/inbox/${state.appId}`);
    await o.page.getByRole("tab", { name: /^Documents/ }).click();
    const inv = o.page.getByRole("list", { name: "Case documents" }).getByRole("listitem").filter({ has: o.page.getByRole("button", { name: `View masked copy of ${CLEAR}` }) });
    await expect(inv.getByText("Readable and consistent")).toBeVisible({ timeout: READ });
    await expect(inv.getByText("Previous versions (1)")).toBeVisible();
    await o.page.getByRole("tab", { name: "Decision" }).click();
    await o.page.getByLabel("Your reason").fill("All documents read clearly and agree after the replacement.");
    // nothing is selected for the officer: a reason alone records nothing
    for (const r of await o.page.getByRole("radio").all()) await expect(r).not.toBeChecked();
    await expect(o.page.getByRole("button", { name: "Record decision" })).toBeDisabled();
    await o.page.getByRole("radio", { name: /^Approve/ }).check();
    // required papers are missing: approval stays locked until the officer has acknowledged that
    await expect(o.page.getByRole("button", { name: "Record decision" })).toBeDisabled();
    await o.page.getByRole("checkbox", { name: /^Missing: / }).check();
    await o.page.getByRole("button", { name: "Record decision" }).click();
    const dlg = o.page.getByRole("dialog", { name: "Confirm your decision" });
    await expect(dlg).toContainText("Approve");
    await dlg.getByRole("button", { name: "Confirm decision" }).click();
    await expect(o.page.getByText("Decision recorded and written to the permanent history.")).toBeVisible();
    await o.ctx.close();

    const w = await fresh(browser);
    await signIn(w.page, "owner", OWNER.email);
    await expect(w.page).toHaveURL(/#\/files$/);
    await w.page.goto(`/#/files/${state.appId}`);
    await expect(w.page.getByText("Decision recorded: approved")).toBeVisible({ timeout: 30_000 });
    await expect(w.page.getByText("Your reviewer has approved this application.")).toBeVisible();
    await expect(w.page.getByText(/A person made this decision, not the software/)).toBeVisible();
    await expect(w.page.getByLabel("Processing stages").getByText("Completed")).toBeVisible();
    await expect(w.page.getByRole("button", { name: /Replace this file/ })).toHaveCount(0); // decided: no more replacing
    await shot(w.page, "owner-decision-desktop");
    await w.ctx.close();
  });

  test("manager sees the workflow activity and overrides an assignment with a mandatory reason", async ({ browser }) => {
    await assignTo(browser, state.app2!, OFFICER.email);
    const { ctx, page } = await fresh(browser);
    await signIn(page, "manager", "manager@kycbot.test");
    await expect(page.getByRole("heading", { name: "AI operations" })).toBeVisible();
    const cases = page.getByLabel("Case totals");
    await expect(cases.getByText("Cases", { exact: true })).toBeVisible();
    await expect(page.getByLabel("Supervisor actions by execution mode").getByText("Sample mode", { exact: true })).toBeVisible();
    await expect(page.getByText("Not run").first()).toBeVisible(); // evaluation was never run: say so
    await expect(page.getByRole("table", { name: "Workers" }).getByText("Alive")).toBeVisible();
    await expect(page.getByRole("table", { name: "Recent audit entries" })).toBeVisible();
    await shot(page, "manager-overview-desktop");
    await page.getByRole("tab", { name: /^Workflow/ }).click();
    await expect(page.getByRole("table", { name: "Reading jobs" })).toBeVisible();
    await expect(page.getByRole("table", { name: "Supervisor runs" })).toBeVisible();
    await expect(page.getByRole("table", { name: "Recent assignments" })).toBeVisible();
    await shot(page, "manager-workflow-desktop");
    await page.getByRole("tab", { name: "Cases & overrides" }).click();
    await page.getByLabel("Case", { exact: true }).first().selectOption(state.app2!);
    const officer = page.getByLabel("New officer");
    const options = await officer.locator("option").allTextContents();
    const other = options.findIndex((t, i) => i > 0 && !t.includes(OFFICER.name));
    expect(other).toBeGreaterThan(0);
    await officer.selectOption({ index: other });
    await page.getByLabel(/^Reason \(required/).first().fill("short");
    await expect(page.getByRole("button", { name: "Reassign case" })).toBeDisabled(); // a reason is mandatory
    await page.getByLabel(/^Reason \(required/).first().fill("Balancing workload ahead of the audit week.");
    await page.getByRole("button", { name: "Reassign case" }).click();
    await expect(page.getByText(/Case reassigned/)).toBeVisible();
    // recommendation override also needs a reason; decision review lists the officer's decision
    await page.getByLabel("Your recommendation").fill("request_more_documents");
    await page.getByLabel(/^Reason \(required/).nth(1).fill("x");
    await expect(page.getByRole("button", { name: "Record override" })).toBeDisabled();
    await expect(page.getByRole("table", { name: "Decisions" }).getByText(state.appId!)).toBeVisible();
    await shot(page, "manager-cases-desktop");
    await page.getByRole("tab", { name: "Governance" }).click();
    await expect(page.getByRole("heading", { name: "Role migrations" })).toBeVisible();
    await expect(page.getByText("History unbroken")).toBeVisible();
    await ctx.close();
  });

  test("the three portals render on a phone without side scrolling", async ({ browser }) => {
    for (const [role, email, name, wait] of [["owner", OWNER.email, "owner", "Your applications"], ["officer", OFFICER.email, "officer", "Your cases"], ["manager", "manager@kycbot.test", "manager", "AI operations"]] as const) {
      const { ctx, page } = await fresh(browser, MOBILE);
      await signIn(page, role, email);
      await expect(page.getByRole("heading", { name: wait })).toBeVisible();
      await expect(page.getByRole("button", { name: "Open menu" })).toBeVisible();
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
      await shot(page, `${name}-home-mobile`);
      if (role === "owner") {
        await page.getByRole("button", { name: `Open application ${state.appId}` }).click();
        await expect(page.getByRole("list", { name: "Your documents" })).toBeVisible();
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
        await shot(page, "owner-application-mobile");
      }
      if (role === "officer") {
        await page.getByRole("tab", { name: /^All assigned/ }).click(); // the case is decided, so it left Pending reviews
        await page.getByRole("button", { name: `Open case ${state.appId}` }).click();
        await expect(page.getByRole("tab", { name: "AI Copilot" })).toBeVisible(); // the copilot is a tab on narrow screens
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
        await shot(page, "officer-case-mobile");
      }
      if (role === "manager") {
        await page.getByRole("tab", { name: "Workflow" }).click();
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
        await shot(page, "manager-workflow-mobile");
      }
      const tabs = page.getByRole("tab");
      for (let i = 0; i < (await tabs.count()); i++) { // wide tables scroll inside their own box, never the page
        await tabs.nth(i).click();
        await expect(tabs.nth(i)).toHaveAttribute("aria-selected", "true");
        await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth), { message: `${name} tab ${i}` }).toBeLessThanOrEqual(1);
      }
      await ctx.close();
    }
  });
});

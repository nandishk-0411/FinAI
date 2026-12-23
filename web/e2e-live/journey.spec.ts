import { expect, test, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

/** One complete journey with a real model and real Docling. Needs LIVE_PASSWORD, LIVE_DOCS (from
 *  scripts/make_demo_documents.py) and LIVE_OUT (screenshots and notes). Synthetic data only. */
const PW = process.env.LIVE_PASSWORD!;
const DOCS = process.env.LIVE_DOCS!;
const OUT = process.env.LIVE_OUT!;
const RUN = Date.now().toString(36);
const OWNER = { name: "Demo Owner", email: `owner.${RUN}@example.com`, org: process.env.LIVE_BUSINESS || "Sample Business" };
const OFFICER = { name: "Demo Officer", email: `officer.${RUN}@example.com`, branch: "Live Branch" };
const doc = (n: string) => path.join(DOCS, n);
const note = (k: string, v: string) => { fs.appendFileSync(path.join(OUT, "notes.md"), `\n### ${k}\n${v}\n`); console.log(`${k}: ${v.slice(0, 160).replace(/\n/g, " | ")}`); };
const shot = (page: Page, n: string) => page.screenshot({ path: path.join(OUT, `${n}.png`), fullPage: true });
const problems: string[] = [];

async function session(page: Page) {
  page.on("console", (m) => { if (m.type() === "error") problems.push(`console: ${m.text().slice(0, 160)}`); });
  page.on("response", (r) => { if (r.status() >= 400 && r.url().includes("/api/")) problems.push(`${r.status()} ${new URL(r.url()).pathname}`); });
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
const text = async (page: Page, name: string | RegExp) => (await page.getByRole("region", { name }).or(page.getByLabel(name)).first().innerText()).trim();

test("live Gemini journey", async ({ browser, request }) => {
  // manager: invite an officer and take the seeded demo officer out of the pool
  const login = await (await request.post("/api/auth/login", { data: { email: "manager@kycbot.test", password: PW } })).json();
  const mgr = { Authorization: `Bearer ${login.token}` };
  for (const u of await (await request.get("/api/manager/staff", { headers: mgr })).json())
    if (u.email === "officer@kycbot.test") await request.patch(`/api/manager/staff/${u.id}`, { headers: mgr, data: { is_active: false } });
  const m = await (await browser.newContext()).newPage(); await session(m);
  await signIn(m, "manager", "manager@kycbot.test");
  await m.getByRole("tab", { name: "Officers & access" }).click();
  await m.getByLabel("Branch").fill(OFFICER.branch);
  await m.getByRole("button", { name: "Generate code" }).click();
  const code = (await m.getByRole("status").filter({ hasText: "New code" }).textContent())!.match(/PD-[0-9A-F]{10}/)![0];
  const o = await (await browser.newContext()).newPage(); await session(o);
  await signUp(o, "officer", OFFICER, OFFICER.branch, code);
  await expect(o.getByRole("heading", { name: "Your cases" })).toBeVisible();

  // 1-6 owner submits; Docling reads; privacy masks; agents analyse; officer assigned; owner sees progress
  const w = await (await browser.newContext()).newPage(); await session(w);
  await signUp(w, "owner", OWNER, OWNER.org);
  await w.getByRole("button", { name: "Start application" }).click();
  await expect(w).toHaveURL(/#\/files\/APP-/);
  const appId = w.url().split("/").pop()!;
  const t0 = Date.now();
  w.on("requestfinished", (r) => { if (r.method() === "POST" && /\/(documents|replace)$/.test(new URL(r.url()).pathname)) note("upload request", `${new URL(r.url()).pathname.split("/").pop()} answered in ${Math.round(r.timing().responseEnd)} ms`); });
  await w.getByLabel("Choose documents to upload").setInputFiles([doc("invoice_with_problems.png"), doc("partnership_deed.pdf")]);
  const docs = w.getByRole("list", { name: "Your documents" });
  await expect(docs.getByText("invoice_with_problems.png")).toBeVisible({ timeout: 30_000 });
  note("upload accepted", `${Date.now() - t0} ms, application ${appId}`);
  await expect(w.getByText(/Officer: (?!Being)/)).toBeVisible({ timeout: 600_000 });
  await expect(docs.getByText(/Needs a clearer copy|Needs attention|clearer/i).first()).toBeVisible({ timeout: 300_000 });
  note("time to officer assigned and findings", `${Math.round((Date.now() - t0) / 1000)} s`);
  await w.getByLabel("Your question").fill("What do you still need from me?");
  await w.getByRole("button", { name: "Ask", exact: true }).click();
  const chat = w.getByRole("log", { name: "Chat history" });
  await expect(chat.getByText(/KYCBOT assistant/).first()).toBeVisible({ timeout: 180_000 });
  note("customer chatbot", await chat.innerText());
  note("owner page", await w.locator("main").innerText());
  await shot(w, "1-owner-waiting");

  // 7 officer: masked documents and copilot
  await o.reload();
  await o.getByRole("button", { name: `Open case ${appId}` }).click({ timeout: 120_000 });
  await expect(o.getByRole("heading", { name: "AI case brief" })).toBeVisible();
  note("officer brief", await o.locator("main").innerText());
  await shot(o, "2-officer-brief");
  await o.getByRole("tab", { name: /^Documents/ }).click();
  await o.getByRole("button", { name: "View masked copy of partnership_deed.pdf" }).click();
  const viewer = o.getByRole("region", { name: /^Masked copy of/ });
  await expect(viewer.locator("iframe, img, [aria-label='Masked text']").first()).toBeVisible({ timeout: 300_000 });
  await o.waitForTimeout(3000);
  await shot(o, "3-officer-masked");
  await o.getByLabel("Ask about this case").fill("Which figures on the invoice disagree? Cite the lines.");
  await o.getByRole("button", { name: "Ask the copilot" }).click();
  const log = o.getByRole("log", { name: "Copilot conversation" });
  await expect(log.getByText(/AI model|AI unavailable|Automated summary|Sample mode/).first()).toBeVisible({ timeout: 240_000 });
  note("officer copilot", await log.innerText());
  await shot(o, "4-officer-copilot");

  // 8 replacement request reaches the owner (send the draft if the officer has to)
  await o.getByRole("tab", { name: /^Communication/ }).click();
  await o.waitForTimeout(2000);
  note("communication tab before", await o.locator("main").innerText());
  const draft = o.getByLabel("Edit draft reply").first();
  if (await draft.count()) {
    await draft.fill("Please upload a clearer copy of invoice_with_problems.png: the total does not match quantity x rate and one number is hard to read.");
    await o.getByRole("button", { name: /Send to owner/ }).first().click();
    await expect(o.getByText("Sent to the owner.")).toBeVisible();
    note("replacement request", "officer edited the draft and sent it");
  } else note("replacement request", "no draft waiting (published automatically)");
  await w.reload();
  await expect(w.getByRole("list", { name: "Outstanding requirements" })).toBeVisible({ timeout: 120_000 });
  note("owner outstanding", await w.getByRole("list", { name: "Outstanding requirements" }).innerText());
  await shot(w, "5-owner-request");

  // 9 replacement
  await w.getByLabel("Choose a replacement for invoice_with_problems.png").setInputFiles(doc("invoice_corrected.png"));
  const row = docs.locator(".doc-row").filter({ hasText: "invoice_corrected.png" });
  await expect(row.getByText(/Readable and consistent|With the bank team|Needs a clearer copy/)).toBeVisible({ timeout: 600_000 });
  await w.waitForTimeout(8000);
  note("after replacement, document row", await row.innerText());

  // 10 officer decides
  await o.goto(`/#/inbox/${appId}`); await o.reload();
  await o.getByRole("tab", { name: "Decision" }).click();
  await o.waitForTimeout(3000);
  const boxes = o.getByRole("checkbox");
  note("open findings at decision", (await boxes.count()) ? await o.getByRole("group", { name: /Approving over open findings/ }).innerText() : "none");
  for (let i = 0; i < (await boxes.count()); i++) await boxes.nth(i).check();
  await o.getByLabel("Your reason").fill("Reviewed the masked documents and the replacement invoice; remaining findings accepted for this synthetic demonstration.");
  await shot(o, "6-officer-decision");
  const record = o.getByRole("button", { name: "Record decision" });
  if (await record.isDisabled()) note("decision blocked", await o.locator("main").innerText());
  await record.click();
  await o.getByRole("dialog", { name: "Confirm your decision" }).getByRole("button", { name: "Confirm decision" }).click();
  await expect(o.getByText("Decision recorded and written to the permanent history.")).toBeVisible();

  // 11 owner: consolidated outcome
  await w.reload();
  await expect(w.getByText("Decision recorded: approved")).toBeVisible({ timeout: 120_000 });
  await w.waitForTimeout(5000);
  note("owner final page", await w.locator("main").innerText());
  await shot(w, "7-owner-report");

  // 12 manager
  await m.goto("/#/console"); // signed in since the start
  await m.reload();
  await expect(m.getByRole("heading", { name: "AI operations" })).toBeVisible();
  await m.waitForTimeout(3000);
  note("manager overview", await m.locator("main").innerText());
  await shot(m, "8-manager-overview");
  await m.getByRole("tab", { name: /^Workflow/ }).click();
  await m.waitForTimeout(2000);
  note("manager workflow", await m.locator("main").innerText());
  await shot(m, "9-manager-workflow");
  note("http and console errors seen", [...new Set(problems)].join("\n") || "none");
});

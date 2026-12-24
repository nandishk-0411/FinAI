import { ArrowLeft, Check, FileCheck2, ShieldCheck, Users } from "lucide-react";

export type PricingGo = (dest: "home" | "signin-manager") => void;

const INCLUDED = [
  "The Reader, Smart Checker, Investigator, Case Partner and Reply Assistant for every officer at the branch",
  "Officer seats for that branch — the branch manager adds and removes their own officers (self-serve invites, coming soon)",
  "Up to 100 SME/business owner onboardings per branch per month",
  "Maker-checker decisions with a mandatory reason, an immutable audit log, and PDF/JSON export",
  "Every flag cited to its source record and the RBI KYC Directions paragraph it relates to",
];

const SPECIALISTS = [
  { n: "Smart Checker — not AI", d: "Plain-Python rules: invoice arithmetic, PAN/GSTIN format, cross-document matches. No AI, the same answer every time." },
  { n: "The Reader", d: "Turns an owner's uploaded papers into checked fields, with personal details covered before anyone — human or AI — reads them." },
  { n: "The Investigator", d: "Explains a discrepancy the Smart Checker found, with the everyday reasons and the one document that would settle it." },
  { n: "Case Partner & Reply Assistant", d: "Carries a business's history across visits and drafts answers from the case file. The officer always decides." },
];

const FAQ = [
  { q: "How are officers added to a branch?", a: "Today, send us your branch's officer list and we create their sign-in codes. Self-serve invites from the Manager console — so a manager can add or remove their own officers directly — are on the roadmap, included in this plan once live." },
  { q: "What happens after 100 onboardings in a month?", a: "This is a marketing preview of the plan, not a live billing system — overage handling, billing cycles and invoicing will be confirmed before this plan goes live for a branch." },
  { q: "Does this cost cover more than one branch?", a: "The price is per branch, per month. A bank with several branches would take one subscription for each branch that wants KYCBOT." },
  { q: "Is this plan active today?", a: "This page describes the offer. Signing up, payment and automatic officer limits are not wired up yet — reach out to your KYCBOT contact to arrange a branch pilot." },
];

export default function Pricing({ go }: { go: PricingGo }) {
  return (
    <div style={{ minHeight: "100vh" }}>
      <header className="row center" style={{ justifyContent: "space-between", padding: "18px 28px", borderBottom: "1px solid var(--line)" }}>
        <div className="brand"><span className="mark" aria-hidden="true" />KYCBOT<small>Branch pricing</small></div>
        <div className="row wrap">
          <button type="button" className="btn" onClick={() => go("home")}><ArrowLeft size={16} aria-hidden="true" />Back to the front door</button>
          <button type="button" className="btn primary" onClick={() => go("signin-manager")}>Manager sign in</button>
        </div>
      </header>

      <main className="stack" style={{ padding: "36px 28px 64px" }}>
        <section className="hero-card" style={{ gridTemplateColumns: "minmax(0,1fr)", borderBottom: "none" }}>
          <div className="hero-copy">
            <span className="hero-eyebrow">Pricing for a bank branch</span>
            <h2>One plan per branch, priced for a pilot</h2>
            <p>KYCBOT gives a branch&apos;s officers four AI specialists and a non-AI Smart Checker for SME business-owner onboarding — document checks, registry-style reconciliation and a cited case file, with the officer always making the final call.</p>
            <p className="pill look" style={{ marginTop: 14 }}>Proposed pilot subscription — billing is not yet implemented</p>
          </div>
        </section>

        <section className="card" aria-label="Plan details">
          <span className="pill info">Monthly · per branch</span>
          <div className="stat-row" style={{ margin: "14px 0" }}>
            <div className="stat-tile"><b>₹2,500</b><span>per branch, per month</span></div>
            <div className="stat-tile"><Users size={18} className="stat-ico" aria-hidden="true" /><b>100</b><span>owner onboardings included / month</span></div>
          </div>
          <ul className="plain" style={{ display: "grid", gap: 10, paddingLeft: 0, listStyle: "none" }}>
            {INCLUDED.map((t) => (
              <li key={t} className="row" style={{ alignItems: "flex-start" }}>
                <Check size={17} aria-hidden="true" style={{ flex: "none", marginTop: 3, color: "var(--amber)" }} />
                <span>{t}</span>
              </li>
            ))}
          </ul>
          <div className="row wrap" style={{ marginTop: 18 }}>
            <button type="button" className="btn primary" onClick={() => go("signin-manager")}>Manager sign in</button>
            <button type="button" className="btn" onClick={() => go("home")}>See how officers use it</button>
          </div>
          <p className="hint" style={{ marginTop: 14 }}>Marketing preview only — self-serve sign-up, officer invites and billing are not switched on yet. This page is for a branch manager evaluating KYCBOT, not an active purchase.</p>
        </section>

        <section aria-label="What every officer seat includes">
          <h3>What every officer seat includes</h3>
          <div className="grid2" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))" }}>
            {SPECIALISTS.map((s) => (
              <div className="card" key={s.n}>
                <h2 style={{ fontSize: 16 }}>{s.n}</h2>
                <p className="t2">{s.d}</p>
              </div>
            ))}
          </div>
        </section>

        <section aria-label="Why a bank can trust this">
          <div className="grid2">
            <div className="card row" style={{ alignItems: "flex-start" }}>
              <ShieldCheck size={22} aria-hidden="true" style={{ flex: "none", color: "var(--amber)" }} />
              <div><b>Humans decide</b><p className="t2">Software never approves an onboarding. Every decision is maker-checker, with a reason and an audit trail.</p></div>
            </div>
            <div className="card row" style={{ alignItems: "flex-start" }}>
              <FileCheck2 size={22} aria-hidden="true" style={{ flex: "none", color: "var(--amber)" }} />
              <div><b>Traceable</b><p className="t2">Every flag cites its source document and the RBI KYC Directions paragraph it relates to.</p></div>
            </div>
          </div>
        </section>

        <section aria-label="Questions a branch manager asks first">
          <h3>Questions a branch manager asks first</h3>
          <dl className="kv" style={{ gridTemplateColumns: "1fr", gap: "4px 0" }}>
            {FAQ.map((f) => (
              <div key={f.q} style={{ margin: "10px 0" }}>
                <dt style={{ color: "var(--t1)", fontWeight: 600 }}>{f.q}</dt>
                <dd className="t2" style={{ margin: "4px 0 0" }}>{f.a}</dd>
              </div>
            ))}
          </dl>
        </section>

        <p className="hint">This is a demo workspace. Figures and officer names on this page and elsewhere in KYCBOT are synthetic examples, not real customer data.</p>
      </main>
    </div>
  );
}

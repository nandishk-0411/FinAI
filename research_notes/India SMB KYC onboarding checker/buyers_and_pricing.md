# India buyers and pricing for an SMB account-onboarding document verification tool (PAN, GSTIN, registration records)

Research date: December 2026. Method: web search plus page fetches; ~14 tool calls. Items marked ESTIMATE are my own reasoning, not sourced facts. Several fetches failed (ThePrint, Business Standard 403, J&K Bank PDF unreadable), so gaps are significant.

## 1. Which organizations buy, and who inside?

### Takeaway
Evidence of actual buying is strongest for public sector and cooperative-adjacent banks via formal RFPs (SBI, Bank of Baroda, J&K Bank, Central Bank, SIDBI, Bank of Maharashtra) for KYC-adjacent tools (Video KYC, eKYC, CKYCR). I found no tender specifically for SMB/KYB document verification and no published named budget-owner titles; the buyer-role mapping below is largely inference.

### Cited Findings
- J&K Bank issued an e-RFP (dated Dec 2025 by URL path) for "Supply, Implementation and Maintenance of Video KYC Solution for CKYC-ReKYC Journeys" (111-page PDF; contents unreadable by my tool, so no EMD/value/criteria) — [J&K Bank tender](https://www.jkb.bank.in/sites/default/files/2025-12/e-Tender-Supply-Implementation-Maintenance-Video%20KYC%20Solution-CKYC-ReKYC%20Journeys.pdf)
- Bank of Baroda issued a Video KYC RFP (2020) requiring compliance with RBI V-CIP guidelines — [BoB RFP](https://www.bankofbaroda.in/writereaddata/Portal/Tender/2868_1/1_RFP_for_Video_KYC_V4_1.pdf)
- SIDBI issued an eKYC software RFP (2018) for Aadhaar authentication and e-KYC, and its pre-bid clarifications show a requirement that no footprint of video call/photo reside outside the bank data centre — [SIDBI RFP](https://development.sidbi.in/files/tenders/Procurement_of_EKYC_Software.pdf); [SIDBI pre-bid clarifications](https://development.sidbi.in/files/tenders/2023-09-19-171439-phzr1-Clarifications-to-Pre-bid-queries.pdf)
- Central Bank of India has a financial-inclusion gateway RFP under GeM tender GEM/2025/B/6804900 (shows banks procure on GeM) — [Central Bank RFP](https://centralbank.bank.in/sites/default/files/2025-11/RFP_FIGSCR_compressed_0.pdf)
- Bank of Maharashtra and Bank of Baroda have run CKYCR implementation RFPs — [Bank of Maharashtra RFP](https://bankofmaharashtra.in/writereaddata/documentlibrary/92f90486-17c3-4f87-97d9-79dbed0c38dc.pdf); [BoB CKYCR RFP](https://www.bankofbaroda.in/writereaddata/Portal/Tender/423_1/1_RFP_CKYCR_1-11-17.pdf)
- SBI circles run empanelment RFPs for field "verification agencies" (address/customer-point verification), a manual analogue of what the tool would automate — [SBI Thiruvananthapuram RFP](https://sbi.co.in/webfiles/uploads/files_2324/13040231842-RFP%20Tender%20Notice%20final.pdf)
- RBI has reissued KYC rules as entity-type-specific directions in 2025 (Regional Rural Banks, Urban Co-operative Banks, Small Finance Banks), so these segments each carry their own KYC obligations — [RBI Master Directions search result e.g. id=13040](https://www.rbi.org.in/SCRIPTs/BS_ViewMasDirections.aspx?id=13040)
- Under RBI KYC rules (2016 direction, 2023 summary), sole proprietorships need proprietor KYC plus two business documents, including Udyam certificate or GST certificate; companies/partnerships have a >10% beneficial-owner threshold — [Banklaw summary](https://banklaw.in/manage/images/services/558308370KYCunderRBIMasterDirection-QuickSummary-7.7.2023.pdf) (2023 summary; current wording not verified)
- Cashfree's GST verification page targets "Banks" and "Lending and micro-financing platforms", names no bank customers — [Cashfree](https://www.cashfree.com/gst-verification/)

### Inferences
- ESTIMATE/inference: By segment, likeliest first buyers: (1) small finance banks, private banks and NBFCs (faster, API-friendly procurement; not evidenced by tenders here); (2) PSBs via formal RFP/GeM (evidenced, but slow); (3) UCBs/cooperatives (many, small tickets; typically buy via core-banking/sponsor vendors; unevidenced here).
- Inference on roles: economic buyer is likely the CTO/CDO or head of operations/retail-MSME operations; the Chief Compliance Officer/PMLA principal officer is the key influencer or veto holder because the tool touches RBI KYC compliance. Not confirmed by a source.
- Existing RFPs are for Video KYC/CKYCR, so an SMB KYB checker may be bought as an add-on module or via an existing vendor rather than a stand-alone RFP.

### Gaps
- No named budget-owner titles found in any tender (documents unreadable/not searched in depth).
- No tender found specifically for KYB / GST / Udyam / MCA verification.
- No evidence found on payments banks or NBFC buying patterns.

## 2. Published spend and price benchmarks

### Takeaway
Per-call prices for PAN/GST/Udyam/CIN checks are in the low rupees (about Rs 0.5 to 3 per call at small volume, per reseller/vendor listings); enterprise rates are unpublished. RegTech market size estimates for India differ widely (about USD 0.3 to 0.6 billion in 2024-25). Banks' tech spend is about 6-10% of opex.

### Cited Findings
- GSTZen GST validator API: Rs 3,500 for 5,000 calls/yr, Rs 5,000 for 10,000, Rs 8,250 for 25,000; excl. taxes, prices may change at renewal — [GSTZen](https://gstzen.in/gst-validator-api-pricing-details)
- Cashfree: pay-per-verification, no published rate; Rs 100 free trial credit; enterprise custom pricing; offers GSTIN, PAN (bulk up to 10,000), but Udyam and CIN not mentioned on that page — [Cashfree](https://www.cashfree.com/gst-verification/)
- Setu lists PAN, Detailed GST, PAN to GST, Udyam, Udyog, CIN verification, but with no published prices (contact sales) — [Setu](https://setu.co/data/kyc/pan/). A search snippet claimed Rs 1.5 per PAN verification at Setu but the page I fetched did not show it; treat as unverified.
- Unverified commercial claims: an aggregator page claims Rs 1.32/PAN call (raw-IP domain, unreliable) — [sslip.io page](https://13-207-197-216.sslip.io/); IndiaMART lists an NSDL-based PAN API at Rs 3/transaction — [IndiaMART](https://m.indiamart.com/proddetail/pan-verification-api-25686804748.html)
- Infyner: about Rs 1 per credit, bulk APIs per record, credits valid 12 months; CIN lookup free daily up to a limit — [Infyner](https://www.infyner.com/api-pricing)
- MCA has no public API per one vendor (commercial claim); CompanyData lists master data from USD 0.02 per credit — [CompanyData](https://companydata.com/mca-api/)
- InstaFinancials PAN/Udyam tool shows Rs 0-15 per company for a basic report; MCA data APIs unpublished pricing — [InstaFinancials](https://www.instafinancials.com/insta-tools/PAN-Udayam.html)
- CKYC registry fees: Rs 0.80 + tax to create a record, Rs 1.10 + tax to download (IAMAI whitepaper) — [IAMAI](https://iamai.in/sites/default/files/research/Whitepaper%20KYC%20Bureau_0.pdf)
- Per-KYC cost to banks: MicroSave (2016) found full bank onboarding costs in a Rs ~100-380 range depending on category (table labels unclear; dated) — [MicroSave](https://www.microsave.net/wp-content/uploads/2016/08/MicroSave_KYC_Harmonisation_Study_Report.pdf). Vendor consultancy calculator (unsourced): Aadhaar eKYC Rs 3-7, Video KYC Rs 50-150, physical KYC Rs 200-500 — [Upgrowth](https://upgrowth.in/calculator/kyc-cost-calculator)
- India RegTech market: IMARC USD 606.3 million (2025), USD 731.0 million (2026), USD 2,402.3 million (2034), CAGR 16.03%; "Banks" is the first listed end-user segment (no value given) — [IMARC](https://www.imarcgroup.com/india-regtech-market). BlueWeave: USD 302.42 million (2024), 36% CAGR 2025-31 (per search snippet) — [BlueWeave](https://www.blueweaveconsulting.com/report/india-regtech-market/report-sample). The two estimates differ by about 2x.
- Bank tech spend: Reuters (8 May 2024) says Indian banks plan to raise tech spend to about 10% of opex from 6-8%; Gartner estimated USD 11.3 billion spent on tech by India's banking and investment services in 2023; IndusInd 8-10% of cost-to-income; investment areas include tech-driven customer verification — [Reuters via Yahoo](https://uk.finance.yahoo.com/news/indian-banks-step-spends-regulatory-081819063.html). HDFC Bank IT about 7% of spending (May 2024) — [Business Standard](https://www.business-standard.com/amp/companies/news/hdfc-bank-s-it-expense-nearly-7-of-total-spending-says-parag-rao-124051401200_1.html)

### Inferences
- ESTIMATE: Retail list price per single check (PAN or GSTIN) about Rs 0.5-3; bank-scale volume discounts likely push towards Rs 0.5-1.5. An orchestrated "SMB onboarding pack" (PAN + GST + Udyam + CIN + name match + cross-document consistency, with a human-review UI) could plausibly price at Rs 15-60 per onboarded business (my assumption, anchored between API cost of roughly Rs 5-10 for 4-5 calls and Video KYC at Rs 50-150 benchmark). This is not a sourced price.
- Value anchor: if a manual SMB document check costs a branch officer 20-40 minutes (my assumption), a Rs 20-60 fee is well below the labour cost; ties to the unsourced Rs 200-500 physical KYC range.

### Gaps
- No published per-call price for Udyam or MCA/CIN from a primary vendor; no enterprise rate cards.
- No bank-level FY25 IT/compliance budget in rupees; RegTech market numbers are paid-report snippets and inconsistent.
- No recent verified per-KYC cost for Indian banks (MicroSave is 2016).
- Tender values/EMDs/contract sizes not extracted (PDFs unreadable).

## 3. Sales cycle realities (procurement, outsourcing rules, data localisation)

### Takeaway
PSBs buy through RFPs, often on GeM or bank e-procurement portals, with on-premise/in-India data requirements. RBI IT-outsourcing rules (effective Oct 2023) apply to material IT outsourcing and require data-localisation, exit and audit clauses, lengthening diligence for any SaaS.

### Cited Findings
- RBI Master Direction on Outsourcing of IT Services issued 10 April 2023, effective 1 Oct 2023; covers material outsourcing including cloud and data centre services; existing agreements must comply on renewal or within 36 months — [RBI](https://www.rbi.org.in/SCRIPTs/BS_ViewMasDirections.aspx?id=12486); [Khaitan & Co](https://www.khaitanco.com/sites/default/files/2023-05/Ergo_15052023.pdf)
- Agreements must address applicable data localisation requirements and safe data destruction — [Nishith Desai](https://www.nishithdesai.com/default.aspx?id=9588) (I did not read the RBI paragraph itself)
- SIDBI bid clarifications: no trace of video/photo outside the bank data centre — [SIDBI](https://development.sidbi.in/files/tenders/2023-09-19-171439-phzr1-Clarifications-to-Pre-bid-queries.pdf)
- Banks publish RFPs with pre-bid queries/addenda and use GeM (Central Bank GeM bid) — [BoB addendum](https://www.bankofbaroda.in/writereaddata/Portal/Tender/2868_1/2_Addendum-1.pdf); [Central Bank](https://centralbank.bank.in/sites/default/files/2025-11/RFP_FIGSCR_compressed_0.pdf)

### Inferences
- ESTIMATE: PSB cycle 9-18 months from first contact to PO (RFP drafting, pre-bid, technical and commercial evaluation, PoC); private banks/SFBs/NBFCs 3-6 months. Not sourced.
- Because the tool calls government sources (GSTN, NSDL/Income Tax, MCA, Udyam), the vendor likely needs to be a licensed intermediary or resell via an established aggregator; not verified.
- PSB tenders typically favour proven references and turnover thresholds (inference from common RFP practice; I could not read criteria in fetched RFPs), disadvantaging startups unless partnered with a system integrator.

### Gaps
- Tender eligibility criteria (turnover, references) and L1/QCBS evaluation not confirmed.
- No source on empanelment lists for KYC vendors or on SFB/UCB procurement.
- RBI wording on data localisation in the KYC context not read directly.

## 4. Deal-size estimates (all ESTIMATES with assumptions)

### Takeaway
Realistic annual contract values: roughly Rs 5-25 lakh for an SFB/NBFC/small bank, Rs 25 lakh-1.5 crore for a mid-size private bank, and Rs 1-5 crore+ for a large PSB, if priced per onboarded business at Rs 20-50.

### Inferences (ESTIMATE; formulas shown)
- Formula: annual fee = new SMB accounts per year x checks bundle price. Assumptions below are mine; branch counts and account-opening volumes were not found in sources (the RBI Trend and Progress report has branch tables I could not retrieve: [RBI](https://rbi.org.in/scripts/PublicationsView.aspx?Id=23639)).
  - Small SFB/NBFC: 50,000 new SMB/current accounts or merchants/yr x Rs 25 = Rs 12.5 lakh.
  - Mid private bank: 300,000 x Rs 30 = Rs 90 lakh.
  - Large PSB: 1,000,000 x Rs 30 = Rs 3 crore (if rolled out across thousands of branches; first-year pilot likely 10-20% of that).
  - Pure API pass-through alternative: 4 calls x Rs 1.5 = Rs 6 per business; vendor gross margin sits in orchestration and review UI.
  - Seat-based alternative (assumption): Rs 1,000-3,000 per officer per month; 500 officers x Rs 2,000 x 12 = Rs 1.2 crore. No source for seat pricing.
- Sensitivity: price per check is the biggest uncertainty (reseller prices Rs 0.5-3 suggest a thin margin on pure API resale).

### Gaps
- No sourced new-account volumes per bank or SMB onboarding counts; no sourced SaaS seat prices from Indian KYC/KYB vendors.

## Source-quality notes
- Prices from IndiaMART, Apify, sslip.io are low reliability. IMARC/BlueWeave are paid-report summaries. Search snippets for Setu Rs 1.5 not confirmed on the fetched page. ThePrint's "billion dollar KYC industry" article could not be fetched.

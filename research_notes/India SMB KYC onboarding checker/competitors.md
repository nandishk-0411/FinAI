# Competitors: tools verifying SMB onboarding documents against PAN, GSTIN, MCA/Udyam records (five companies)

Research date: 2026-12-11. Method: vendor homepages/product pages fetched directly; search-result summaries used only where flagged. Most vendors publish no price lists. Several "customer" lists are homepage logo walls, which do not prove the customer uses the specific KYB product.

Selection rationale: Signzy, Perfios (Karza) and IDfy are the three Indian vendors most often positioned for bank/NBFC KYB; Surepass is the Indian API-first vendor with the broadest list of registry endpoints and bank logos; Middesk is the leading foreign KYB product, included as the best example of an analyst-reviews-and-approves workflow. Not covered (time limit): Digio, HyperVerge, Setu, Bureau, Moody's/Kompany, Trulioo, Sumsub, Persona.

## 1. What each product verifies (PAN, GSTIN, MCA, Udyam, OCR, cross-document mismatch, cited explanations)

### Takeaway
All four Indian vendors expose registry lookups (GST, Udyam, usually MCA) as APIs. None of the pages I read describes an officer-facing screen that compares uploaded documents field by field against PAN/GST/MCA/Udyam records and cites the source of each mismatch. Middesk has an analyst-review workflow, but its documented coverage is mainly US business registries.

### Cited Findings

**Signzy** (https://www.signzy.com)
- Homepage markets KYB as verifying "registered docs, gov databases, and UBO checks" (Database, Document and UBO checks); it does not name PAN/GSTIN/MCA/Udyam on that page — [Signzy home](https://signzy.com)
- Udyam API validates MSME status and pulls business details using PAN or phone number, and claims to cross-reference owner information — [Signzy blog](https://www.signzy.com/onboarding-msmes-at-scale-kyb-in-tier-2-and-tier-3-markets)
- PAN-to-GST API pulls all GST registrations linked to a business; HSN code extraction is used to check stated business activity against registration — same [Signzy blog](https://www.signzy.com/onboarding-msmes-at-scale-kyb-in-tier-2-and-tier-3-markets)
- Document OCR for regional-language documents (trade licences, utility bills), claimed "90%+ accuracy"; the page says cross-verification "catches discrepancies" but does not explain how mismatches are scored or shown. MCA verification and a standalone PAN verification API are not mentioned on that page — same [Signzy blog](https://www.signzy.com/onboarding-msmes-at-scale-kyb-in-tier-2-and-tier-3-markets)
- A third-party API directory (not Signzy) claims the KYB API pulls MCA, GSTN, PAN and Udyam — [Digiqt directory](https://digiqt.com/api-details/India/onboarding/real-time-video-based-identity-verification/signzy-kyb-api) (secondary, unverified)

**Perfios (Karza, acquired 2022)** (https://perfios.ai)
- KYB entity/document checks listed: GST, HSN code, FSSAI licence, FDA licence, farmers registration, MCA signatories, UDYAM registration, VAT TIN "and more". PAN not listed on that page — [Perfios KYC/KYB](https://perfios.ai/in/products/kyc-kyb)
- OCR listed is for KYC documents, Form 16, ITR-V, cheque, national ID; business-document OCR not described — same page
- "Multiple ID Matching API" compares name, DOB, address across OVDs, bank statements and bureau data (claims 99.84% accuracy); it is not labelled a KYB mismatch check — same page
- Perfios says Karza is now part of Perfios — [Karza LinkedIn](https://linkedin.com/company/karza-technologies); Karza KGST/KITR products for SME underwriting — [ThePrint advertorial](https://theprint.in/theprint-valuead-initiative/how-karzas-kgst-and-kitr-are-making-credit-underwriting-for-smes-simpler-and-faster/1068770) (sponsored content)

**IDfy** (https://www.idfy.com)
- Separate API pages exist for GST, MCA and Udyam: GST API returns registered name/address, business type, GST status, registration date — [IDfy GST API](https://idfy.com/gst-api); [IDfy Udyam](https://idfy.com/udyam-verification-api) (page titles seen in search; MCA page not fetched)
- Homepage lists "Merchant & Business Due Diligence" use case and says IDfy catches "Document tampering", with no detail — [IDfy home](https://www.idfy.com)
- PAN API described mainly for individuals/merchants; business-PAN KYB flow not confirmed (from search summary only)

**Surepass** (https://surepass.io)
- Product pages exist for PAN verification, MCA-filed-document "Business" analysis, MSME/Udyam registration check; GSTIN not mentioned on the pricing page but has its own APIs: GST Verification (returns business name, status, state), PAN-to-GST, GST monitoring, GST analysis — [Surepass pricing page](https://www.surepass.io/pricing/) (the page fetched in an earlier attempt; the exact URL later returned 404 so re-check), [GST Verification API](https://surepass.io/gst-verification-api/), [PAN to GST](https://surepass.io/pan-to-gst-api/)

**Middesk** (https://www.middesk.com)
- Verifies business identity (KYB), fraud, risk, registration, monitoring; claims "400+ government and authoritative sources" and a release headline says "Coverage more than doubles, adding 65+ countries"; countries not listed on page — [Middesk home](https://www.middesk.com). No evidence found of PAN/GSTIN/MCA/Udyam coverage.
- Signzy publishes a competitor comparison — [Signzy vs Middesk](https://www.signzy.com/blogs/signzy-vs-middesk-comparision) (not fetched; vendor-biased)

### Inferences
- Indian vendors sell building blocks (APIs) more than a finished officer workbench; the idea's differentiator is the cross-document comparison plus cited explanation.
- Middesk's coverage of Indian registries is unconfirmed, so it is a workflow reference, not a direct competitor in India.

### Gaps
- No vendor page found describing field-level mismatch output with source citations.
- Did not read Signzy's/IDfy's API docs or demos, which may show more.

## 2. Named customers

### Takeaway
Banks appear on logo walls for all four Indian vendors; none of the pages tie a named bank to the specific KYB/document-checking product.

### Cited Findings
- Signzy homepage logos (Trusted by 500+ global companies): ICICI Bank, HSBC, Citi, Amazon Pay, Mastercard, Stripe and others; not product-specific — [Signzy home](https://signzy.com). A third-party directory also names ICICI, Razorpay, Lendingkart, Navi, PayU (secondary) — [Digiqt](https://digiqt.com/api-details/India/onboarding/real-time-video-based-identity-verification/signzy-kyb-api). Signzy blog links only one customer story, ASAPP — [blog](https://www.signzy.com/onboarding-msmes-at-scale-kyb-in-tier-2-and-tier-3-markets)
- Perfios KYB page logos: ICICI, HDFC, Axis Bank, Kotak Mahindra, Paytm, Cashfree Payments, Flipkart, Bajaj Finserv, Tata Capital, Bank of Baroda — [Perfios KYC/KYB](https://perfios.ai/in/products/kyc-kyb)
- IDfy: testimonials from people at Kotak Mahindra, Yubi, Aditya Birla, Hero Enterprise, Blackbuck; "500+ enterprises across Asia"; page does not label them bank/NBFC customers — [IDfy home](https://www.idfy.com)
- Surepass logo wall includes IDFC First Bank, HDFC Bank, J&K Bank, SIDBI, FlexiLoans; testimonials from IDFC First Bank, Paytm, Satya Micro Capital, LoanTap, Airtel Payments Bank — [Surepass pricing page](https://www.surepass.io/pricing/). Page does not say which are paying customers.
- Middesk logos: Toast, Mercury, Brex, Ramp, Plaid, Rippling, Cash App, Shopify, Intuit, Revolut, MT Bank, Marqeta; Rho case study (5x onboarding capacity) — [Middesk home](https://www.middesk.com)

### Inferences
- Banks like HDFC, ICICI, IDFC First, J&K Bank buy KYC/KYB APIs generally, so the bank buyer exists, but branch-level officer tooling is not evidenced.

### Gaps
- No tender or case study naming a bank using these vendors for MSME current-account onboarding specifically.

## 3. Published pricing

### Takeaway
No vendor publishes an official rate card. Only third-party estimates exist.

### Cited Findings
- Signzy: no pricing on site (demo CTAs only) — [Signzy home](https://signzy.com). Third-party estimate of about Rs 10-100 per KYB check, unverified — summary from search of [Digiqt](https://digiqt.com/api-details/India/onboarding/real-time-video-based-identity-verification/signzy-kyb-api)
- Perfios: not public ("Book a Demo") — [Perfios KYC/KYB](https://perfios.ai/in/products/kyc-kyb)
- IDfy: not public; links to a BGV cost calculator (background verification, not KYB); sales contact listed — [IDfy home](https://www.idfy.com)
- Surepass: not public; contact sales, free trial advertised — [Surepass GST API](https://surepass.io/gst-verification-api/), [Surepass pricing page](https://www.surepass.io/pricing/) (exact URL returned 404 on a later fetch; the earlier fetch reported no prices)
- Middesk: no per-unit rate on its site; a search summary of its business-onboarding pricing page described a pay-per-use base plan for under 50 businesses/month and a custom plan from $1,000/month, but my direct fetch of that page did not show any amounts, so treat as unconfirmed — [Middesk pricing](https://middesk.com/pricing/business-onboarding). Vendr reports roughly $2-5 per verification at 1,000-5,000 requests/month (third-party estimate) — [Vendr](https://www.vendr.com/marketplace/middesk)
- Reseller reference: Cashfree resells GSTIN/Udyam verification and may publish rates in its docs — [Cashfree KYB](https://www.cashfree.com/docs/secure-id/know-your-business/overview) (not checked for prices)

### Gaps
- No Indian per-check rates from a primary source; a tender/GeM search was not done.

## 4. Gaps relative to the proposed idea (officer-facing workflow, cited mismatch explanation, human-in-the-loop)

### Takeaway
The pages I read emphasise automation and API straight-through processing. Only Middesk explicitly documents human analysts approving, and none documents cited mismatch explanations.

### Cited Findings
- Signzy: describes an automated flow "from document upload to final risk assessment"; no human review stated; mismatch scoring unexplained — [Signzy blog](https://www.signzy.com/onboarding-msmes-at-scale-kyb-in-tier-2-and-tier-3-markets)
- Perfios: promotes straight-through processing; says its models reduce cases needing manual intervention; no human-review workflow described — [Perfios KYC/KYB](https://perfios.ai/in/products/kyc-kyb)
- IDfy: no workflow detail on KYB on the homepage — [IDfy home](https://www.idfy.com)
- Surepass: sells individual API endpoints; no workflow described on pages fetched — [Surepass pricing page](https://www.surepass.io/pricing/)
- Middesk: analyst "reviews, approves, and moves on"; agents "document findings"; "audit-ready"; the word "citations" is not used and its source presentation is not described — [Middesk home](https://www.middesk.com)

### Inferences
- Likely whitespace: an officer-facing, India-specific tool that reads the submitted PAN/GST/incorporation/Udyam documents, compares to registry records, shows each mismatch with the document location and registry source, and leaves approval to the officer. Vendors may build this inside demos or bespoke bank deployments not visible publicly.
- Vendors are also potential data suppliers, not only competitors.

### Gaps
- Product demos, API docs and bank-specific deployments were not reviewed, so absence of a feature on a marketing page is not proof of absence in the product.
- Existence/currency check: each vendor's own site loaded in December 2026 except the Surepass pricing URL (404) and Digio/others not examined; no acquisition or shutdown news was found in the searches done.

## Summary table

| Company | Website | Does | Misses vs idea | Customers (logos) | Price |
|---|---|---|---|---|---|
| Signzy | https://www.signzy.com | KYB: Udyam, PAN-to-GST, OCR, UBO | Mismatch explanation, MCA/PAN unclear, human review not stated | ICICI, HSBC, Citi | Not public |
| Perfios (Karza) | https://perfios.ai | KYB: GST, MCA signatories, Udyam, ID matching | Business-doc OCR and cited mismatch not described | ICICI, HDFC, Axis, Kotak, BoB | Not public |
| IDfy | https://www.idfy.com | GST, MCA, Udyam, PAN APIs; due diligence | Officer workflow, citations | Kotak, Yubi, Aditya Birla (testimonials) | Not public |
| Surepass | https://surepass.io | API endpoints: PAN, GST, MCA docs, Udyam | Not a workflow tool | IDFC First, HDFC, J&K Bank, SIDBI | Not public |
| Middesk | https://www.middesk.com | US-centred KYB with analyst workflow | Indian registries unconfirmed; no citations stated | Mercury, Brex, Ramp, Plaid | Not public (third-party estimate $2-5) |

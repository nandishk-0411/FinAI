# India SMB KYC onboarding: regulation and public data rails (as of 2026-12-11)

Research caveat: ~22 tool calls, partly search summaries rather than full primary-text reads. Items marked [PRIMARY-READ] were fetched from the primary page; [SNIPPET] means only seen in a search summary (verify before relying); [VENDOR] means vendor/secondary marketing source. Not covered (no sources found/searched): SEBI KRA, ONDC, OCEN, RBI outsourcing/IT governance directions, data-localisation circulars (beyond V-CIP storage), FIU-IND reporting detail.

## 1. RBI KYC regime (CDD for proprietors/legal entities, V-CIP, CKYCR reliance, periodic updation)

### Takeaway
The 2016 KYC Master Direction has been re-issued as entity-wise "KYC Directions, 2025" (commercial banks version dated 28 Nov 2025), with amendments in Dec 2025 and later "updated as on" versions through late 2026. Key for an automated checker: legal-entity CDD document lists are prescriptive; the entity that last uploaded to CKYCR is responsible for verification (since 29 Dec 2025), which makes CKYCR reuse legally easier but pushes banks to demand current, reliable records.

### Cited Findings
- Commercial Banks KYC Directions, 2025: RBI/DOR/2025-26/169, dated 28 Nov 2025, effective on the day placed on RBI website; applies to commercial banks excluding SFBs, payment banks, LABs. [PRIMARY-READ] — [RBI](https://www.rbi.org.in/scripts/BS_ViewMasDirections.aspx?id=13141)
- That RBI page title showed "Updated as on November 27, 2026" in my fetch (a search summary showed "October 1, 2026" in the index and "December 29, 2025" earlier); versions conflict/unclear, so the current consolidated text must be checked. — [RBI](https://www.rbi.org.in/scripts/BS_ViewMasDirections.aspx?id=13141); [previous versions](https://rbi.org.in/scripts/NotificationPreVersion.aspx?Histid=235&id=13141)
- Beneficial owner thresholds (para 5(1)(iv)): companies >10% shares/capital/profits or control; partnerships >10%; unincorporated bodies >15%; trusts: author, trustee, beneficiaries with >=10%, and anyone with ultimate effective control. [PRIMARY-READ] — [RBI](https://www.rbi.org.in/scripts/BS_ViewMasDirections.aspx?id=13141)
- Company CDD (para 33): certificate of incorporation, MoA/AoA, company PAN, board resolution and power of attorney, BO and attorney-holder documents, senior management names, registered/principal office addresses. Partnership (34): registration certificate, deed, firm PAN, partner names, addresses. Trusts (35), unincorporated bodies (36) similarly listed. Sole proprietors (31-32): two business-activity documents (one if two not possible) plus contact point verification. — [RBI](https://www.rbi.org.in/scripts/BS_ViewMasDirections.aspx?id=13141)
- V-CIP (paras 26-27): usable for new individual and entity onboarding and periodic updation; must block non-India IPs, geo-tag and timestamp video, store records on systems located in India, and accounts opened via V-CIP undergo concurrent audit before becoming operational. — [RBI](https://www.rbi.org.in/scripts/BS_ViewMasDirections.aspx?id=13141)
- Reliance on third party/CKYCR (paras 22-23, 65): records must be obtained immediately; third party must be regulated and not in a high-risk jurisdiction; bank retains ultimate CDD responsibility; CKYCR records retrieved online via KYC Identifier. — [RBI](https://www.rbi.org.in/scripts/BS_ViewMasDirections.aspx?id=13141)
- Amendment 29 Dec 2025 (RBI/2025-26/166): the regulated entity that last uploaded/updated a CKYCR record is responsible for verifying identity/address; a downloading bank need not re-verify those if the record is current and PML-compliant, but keeps other CDD duties. Follows a Department of Revenue office memorandum of 18 Sep 2025. [PRIMARY-READ] — [RBI](https://www.rbi.org.in/scripts/NotificationUser.aspx?Id=13242)
- Periodic updation (para 42): high risk every 2 years, medium 8, low 10; low-risk individuals may transact and update within one year of due date or by 30 June 2026 (whichever later); legal entities with no change can self-declare, changes require re-onboarding; at least three advance intimations and three reminders, implementable by 1 Jan 2026. — [RBI](https://www.rbi.org.in/scripts/BS_ViewMasDirections.aspx?id=13141)
- Predecessor amendments to the 2016 Master Direction: 12 June 2025 (RBI/2025-26/51) added advance-reminder para 38(e) and the low-risk updation relaxation; companion updation circular RBI/2025-26/53 permits Aadhaar OTP e-KYC and V-CIP for updation and updating records from CKYCR notifications; a 2nd amendment RBI/2025-26/75 dated 14 Aug 2025 exists but I did not read its substance. [SNIPPET] — [RBI search listing](https://www.rbi.org.in/Scripts/BS_ViewMasDirections.aspx?id=12866); [June 2025 amendment PDF](https://website.rbi.org.in/documents/d/rbi/mdkycamendments_june122025_rbi)
- Similar entity-wise KYC directions were issued for other REs on 28 Nov 2025 (e.g. RRBs, rural co-op banks, ARCs; updated 29 Dec 2025). [SNIPPET] — [RBI](https://www.rbi.org.in/SCRIPTs/BS_ViewMasDirections.aspx?id=13040)

### Inferences
- Who may legally call/perform KYC: only regulated entities (banks, NBFCs etc.) are bound by these Directions; a third-party onboarding tool is a vendor/outsourced service under the RE, which keeps ultimate responsibility (para 22(5)).
- The Dec 2025 CKYCR clarification lowers re-verification burden for downloading REs, which raises the value of a tool that checks whether a CKYCR record is current and complete.
- Periodic-updation notice duties (three intimations and reminders) create recurring workflow volume, notably for legal entities.

### Gaps
- Did not read paras 38-66 fully (page truncated at 100,000 of 158,132 chars), so legal-entity CKYCR upload timelines and Chapter XI repeal text unconfirmed.
- Did not verify NBFC/SFB versions or the 14 Aug 2025 amendment content.

## 2. CKYCR (Central KYC Records Registry) including legal entities

### Takeaway
CKYCR (run by CERSAI) accepts legal-entity records (went live for legal entities 2 April 2021 per an older presentation), assigns a 14-digit KYC identifier, and is enforced via RBI penalties for failing to upload on time. Access is for registered reporting entities only.

### Cited Findings
- CKYCR legal-entity module live from 2 April 2021; 14-digit KYC identifier generated when no record exists; ~400m records from 5,047 entities in 2021 (dated figures). [SNIPPET, old presentation] — [CERSAI slides](https://figi.itu.int/wp-content/uploads/2021/06/Randhawa_CERSAI.pdf)
- Access model: records retrieved by regulated entities via KYC Identifier under para 65 (see above). — [RBI](https://www.rbi.org.in/scripts/BS_ViewMasDirections.aspx?id=13141)
- Enforcement: RBI penalties explicitly for failing to upload KYC records to CKYCR (see Section 6).

### Inferences
- No public/third-party access to CKYCR identified; a startup would need to work through a registered RE or an authorised intermediary.

### Gaps
- Did not reach ckycindia.in; current record counts, legal-entity upload rules, API access terms unverified. Primary source to check: ckycindia.in.

## 3. Public data rails

### 3a. GST (GSTN)

#### Takeaway
Basic GSTIN lookup is public (portal search with captcha; "Public API" via GSPs without taxpayer consent). Detailed returns/invoice data require taxpayer consent via ASP/GSP, which GSTN tightened in 2025. GSTN is also set up as an Account Aggregator FIP.

#### Cited Findings
- Portal "Search Taxpayer" shows profile (legal/trade name, registration date, constitution, status, taxpayer type) for any GSTIN without login, with captcha. [SNIPPET of official guide] — [GST tutorial](https://tutorial.gst.gov.in/userguide/taxpayersdashboard/Search_Taxpayer_manual.htm)
- Public API (search GSTIN, return track) available via GSPs without consent; detailed data needs taxpayer-enabled API access plus OTP consent. [VENDOR] — [Ginesys](https://www.ginesys.in/blog/gst-public-api-empowering-taxpayers-real-time-compliance-and-data-accuracy); [IRIS](https://irisgst.com/?p=36420)
- GSTN advisory dated 17 Jun 2025: after OTP consent, authorised signatory gets email/SMS naming the ASP and GSP and consent validity. [SECONDARY] — [Taxmann](https://www.taxmann.com/post/blog/gstn-to-launch-otp-alerts-and-access-controls-for-asp-data-use) (page returned HTTP 410 when fetched; relied on search summary)
- From 7 Nov 2025 taxpayers can view and revoke ASP consents on the portal. [SECONDARY] — [Octagst](https://octagst.com/blog/govt-gst-portal-check-api-access)
- Gov permitted GSTN to share consent-based data with RBI's Public Tech Platform for Frictionless Credit (Feb 2024). [SNIPPET] — [Business Standard](https://www.business-standard.com/india-news/govt-permits-gstn-to-share-data-with-rbi-s-frictionless-credit-platform-124022300620_1.html)
- GSTN as FIP on Account Aggregator: Sahamati deck (2022) says GST data shared with AA on explicit consent, 5MB max per session. I could not extract the slide text (compressed PDF); figure from search summary only. [SNIPPET, dated] — [Sahamati](https://sahamati.org.in/wp-content/uploads/2022/12/GST-as-FIP-on-AA_Deep-Dive_Session.pdf)
- GSP list/Protean runs a GSP: — [Protean](https://www.proteantech.in/services/gsp-services)

#### Inferences
- Who may call: GSTIN public lookup is open to anyone on the portal; machine access is through licensed GSPs/ASPs; consent-based data via AA requires being a registered FIU.
- Scraping the captcha portal is likely against terms; no GSTN advisory found either way.

#### Gaps
- No primary gst.gov.in API documentation fetched; GSP eligibility criteria and current AA/GST FIU live status in 2026 unverified.

### 3b. PAN verification

#### Cited Findings
- Income Tax Dept authorised Protean (ex-NSDL e-Gov) to run Online PAN Verification for approved entities; registration required; terms bar passing the service to third parties. Eligible examples listed include PFRDA POPs, IRDAI direct brokers, RBI-approved AD Cat II, MF advisors. [SNIPPET] — [Protean OPV](https://proteantech.in/services/pan-opv); [eligibility](https://tinpan.proteantech.in/services/online-pan-verification/pan-verification-overview.html); [terms](https://tinpan.proteantech.in/downloads/online-pan-verification/Terms%20and%20conditions.pdf)
- Many fintech vendors resell PAN verification APIs. [VENDOR] — [Cashfree](https://www.cashfree.com/docs/api-reference/vrs/v2/pan/verify-pan-sync.md)

#### Gaps
- PAN-Aadhaar linking rules and Income Tax e-filing PAN verify API not researched; whether resale is lawful under Protean terms is unclear (terms say no pass-through; vendors operate as authorised entities themselves).

### 3c. MCA21

#### Cited Findings
- Company/LLP master data can be viewed by the general public on the MCA portal; registered/business users get more services. [SNIPPET] — [MCA](https://www.mca.gov.in/MinistryV2/aboutmasterdata.html); [MCA webinar PDF](https://www.mca.gov.in/Ministry/pdf/WebinarPresentationofMCA21V3LoginRegistrationandCompanyGoLive.pdf)
- No official MCA API found; one guide says no API or bulk download; vendors (e.g. Meon) sell commercial "MCA data" APIs of unverified sourcing. [VENDOR] — [Meon](https://meon.co.in/mca-data-v3-portal-api); [GlobalDatabase](https://www.globaldatabase.com/mca-master-data-company-search-how-to-find-information-on-indian-businesses)

#### Gaps
- Conflicting vendor/official picture; no confirmed official machine-readable route. Check mca.gov.in for any data-sharing/API policy.

### 3d. Udyam

#### Cited Findings
- Udyam portal verifies a URN free; vendors sell Udyam verification APIs (Cashfree etc.), used mainly for priority-sector lending classification. [VENDOR] — [Cashfree](https://www.cashfree.com/docs/api-reference/vrs/v2/udyam/verify-udyam); [Protean](https://www.proteantech.in/articles/fastest-udyam-verification-method/)
- An official "Acceptance of URC document via DigiLocker" PDF exists on udyamregistration.gov.in; I did not read it. — [Udyam](https://udyamregistration.gov.in/docs/Acceptance_URC_Doucment_DigiLocker.pdf)

#### Gaps
- Official Udyam API/permission model unconfirmed.

### 3e. DigiLocker

#### Cited Findings
- DigiLocker Requester entity-locker API specification (Nov 2024) exists with OAuth-style consent; vendors (Cashfree) provide consent-URL-based fetch of documents and note DigiLocker access needs separate activation. [SNIPPET/VENDOR] — [DigiLocker spec](https://entity.digilocker.gov.in/assets/img/Requester%20-%20Entity%20Locker%20API%20Specification_28_11_24.pdf); [Cashfree](https://www.cashfree.com/docs/secure-id/digilocker/digilocker.md)

#### Gaps
- Issuer/requester onboarding eligibility and which entity documents (GST certificate, Udyam, MCA) are issued via DigiLocker not verified.

### 3f. Account Aggregator, OCEN, ONDC
- AA/GST-as-FIP covered in 3a. Bank-data AA, Sahamati framework, OCEN, ONDC: not researched; no sources found. Primary to check: sahamati.org.in.

## 4. Enforcement, mule accounts, AI governance

### Takeaway
RBI continues to fine banks, mostly for CKYCR upload failures and KYC lapses; government and RBI are pushing AI-based mule detection (MuleHunter.AI). FREE-AI (Aug 2025) sets a non-binding framework for AI in finance.

### Cited Findings
- Monghyr-Jamui Central Co-op Bank fined Rs 5 lakh (order 25 Sep 2026, press release 8 Oct 2026) for not uploading customer KYC to CKYCR within prescribed timeline. [PRIMARY-READ] — [RBI PR](https://www.rbi.org.in/scripts/BS_PressReleaseDisplay.aspx?prid=63765)
- Other 2026 penalties (via search summary, unverified): Central Bank of India Rs 63.60 lakh (Mar 2026) incl. BSBD and KYC directions; Nabapalli Co-op Bank Rs 3 lakh (22 Jun 2026) CKYCR; Mysore and Chamarajnagar DCC Bank Rs 1 lakh (Mar 2026). [SNIPPET] — [RBI PR 63022](https://www.rbi.org.in/scripts/BS_PressReleaseDisplay.aspx?prid=63022); [PR 62453](https://www.rbi.org.in/scripts/BS_PressReleaseDisplay.aspx?prid=62453)
- MuleHunter.AI (RBI Innovation Hub): used by 26+ banks as of May 2026; Finance Ministry urged quick adoption; plan to feed I4C Suspect Registry data; FIU-IND issued mule-account guidance (parliament answer, Mar 2026). [SNIPPET] — [Business Today](https://www.businesstoday.in/technology/story/indian-govt-rbi-innovation-signs-ai-pact-to-tackle-financial-frauds-531090-2026-05-12); [Business Standard](https://www.business-standard.com/industry/banking/15-more-banks-to-adopt-rbi-s-mulehunter-fraud-detection-tool-by-october-125080101845_1.html)
- RBI FREE-AI Committee report published 13 Aug 2025: 7 sutras (Trust, People First, Innovation, Fairness, Accountability, Explainability, Resilience), 6 pillars, 26 recommendations incl. board-approved AI policy, AI audits, incident reporting, disclosure to consumers when dealing with AI. Committee recommendations, not a binding direction (my reading). [SNIPPET + KPMG summary] — [RBI report](https://rbi.org.in/Scripts/PublicationReportDetails.aspx?ID=1306); [KPMG](https://kpmg.com/in/en/insights/2025/08/rbi-free-ai-committee-report-on-framework-for-responsible-and-ethical-enablement-of-artificial-intelligence.html)

### Gaps
- No source found on shell-company-specific bank directives. RBI outsourcing/IT governance and data localisation: not researched (only V-CIP India storage requirement confirmed above). Whether RBI has since issued binding AI directions after FREE-AI: not checked.

## 5. DPDP Act 2023 and Rules 2025

### Takeaway
Rules notified 13/14 Nov 2025 (sources differ by one day); Consent Manager framework from ~Nov 2026; main fiduciary obligations (notice, consent, security, breach) apply ~13/14 May 2027. So in Dec 2026 there is a roughly five-month window before core obligations bite.

### Cited Findings
- Phasing: Rules 1, 2, 17-21 immediate; Rule 4 (Consent Manager) after 1 year; Rules 3, 5-16, 22-23 after 18 months. [SNIPPET, multiple secondary] — [Bar & Bench](https://www.barandbench.com/amp/story/law-firms/view-point/meity-notifies-final-digital-personal-data-protection-rules-2025); [SCC Online](https://www.scconline.com/blog/post/2025/12/26/digital-personal-data-protection-rules-2025-key-highlights/); [PIB backgrounder](https://pib.gov.in/PressReleasePage.aspx?PRID=2190655)
- 18-month date given as 13 May 2027 (Bar & Bench) vs 14 May 2027 (AMSS Shardul). SPDI Rules 2011 remain in force meanwhile. [SNIPPET] — [AMSS Shardul](https://www.amsshardul.com/wp-content/uploads/2025/11/Regulatory-Alert-Enforcement-of-DPDP-Act-and-Notification-of-DPDP-Rules.pdf)
- Consent Manager must let principals give/manage/withdraw consent without itself reading the data. [SNIPPET] — [Delhi govt annexure](https://it.delhi.gov.in/sites/default/files/IT/generic_multiple_files/annexure-i.pdf)

### Gaps
- Could not read PIB PDF text (compressed); exact penalty amounts, breach-notification times, retention rules and exemptions for financial-sector/legal-obligation processing not verified. Gazette notification number unconfirmed (G.S.R. 846(E) not confirmed; 843(E) seen for enforcement).

## 6. Urgency/window summary (inferences from findings above)
- Dec 2025 CKYCR reliance clarification and Jan 2026 updation-notice requirement raise KYC workload; low-risk updation grace ended 30 Jun 2026.
- CKYCR upload failures are an active enforcement target through Oct 2026.
- DPDP core obligations land ~mid-May 2027; Consent Manager ecosystem opens from Nov 2026.
- GSTN tightened ASP consent transparency (Jun/Nov 2025), so consent-led GST data flows are the sanctioned path.
- SEBI KRA: not researched.

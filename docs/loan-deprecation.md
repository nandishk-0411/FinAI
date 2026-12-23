# Loan and forecasting deprecation

KYCBOT is a KYC product. Loan prediction, credit forecasting, loan eligibility/approval and
financial forecasting are removed from the active workflow. Only KYC-relevant document and
financial-information checks remain (GSTIN/PAN checks, document completeness, invoice maths,
registry status, bank-statement balance continuity).

## Changed now (code only; no data deleted, no tables dropped)
| Area | Change |
|---|---|
| `src/finai/forecast/` | package removed (SeasonalNaive / TimesFM turnover forecaster) |
| `GET /api/officer/packets/{id}/forecast`, `GET /api/officer/forecasts`, `GET /api/officer/applications/{id}/forecast` | now **410 Gone** |
| MCP | `get_forecast_summary` tool removed from `KycbotTools` and `READ_ONLY` |
| `smart_checker.run_smart_checks` | `sales_trend` (forecast-band) check removed; `series_key` argument kept but ignored |
| `ApplicationService.JOURNEYS` / `POST /api/applications` | only `full_onboarding`; `light_loan_review` is rejected (422) for new applications |
| `agents/decision.py` sample text | "loan documents" wording changed to "banking documents" |
| Tests | forecast tests replaced by tests proving the routes/tool are gone |

## Obsolete but intentionally left in place (data / history)
* Rows with `applications.journey_type = 'light_loan_review'`: still readable.
* `data/synthetic_forecasts/`, `data/synthetic_packets/*/monthly_sales*` fixtures and
  `docs/adr/0010-timesfm-2-5-apache-licence.md` (historical decision record).
* Front end (`web/src/Owner.tsx`, `plain.ts`, `Officer.tsx`, `api.ts`) still has a loan journey tile
  and forecast panel: owned by the front-end track; the API now refuses them.

## Proposed future cleanup migration (NOT applied)
```sql
-- 2027-xx: after confirming no live row uses the retired journey
-- update applications set journey_type='full_onboarding' where journey_type='light_loan_review';
-- (legacy forecast tables: none exist; forecasts were computed on the fly from fixtures)
-- alter table applications add constraint applications_journey_chk check (journey_type = 'full_onboarding') not valid;
```
Also delete the synthetic forecast fixtures and the TimesFM ADR once the audit retention period ends.

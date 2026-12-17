# TimesFM 2.5 (Apache 2.0) over TimesFM 3.0 (non-commercial)

## Status
Accepted

## Context
The sales/GST range check needs a pretrained time-series forecaster. KYCBOT is a commercial B2B product. TimesFM 2.5 is released under Apache 2.0; TimesFM 3.0 is licensed for non-commercial use only (verify current terms before release).

## Decision
Use TimesFM 2.5 through `timesfm[torch]==2.0.2`, pinned. Do not adopt 3.0 unless its licence permits commercial use.

## Consequences
We accept possibly lower forecast accuracy for a clean commercial licence. Forecasts are advisory (`SOFT_FLAG` only). Re-check licences on every upgrade.

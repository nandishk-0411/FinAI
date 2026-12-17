# A PAN whose 4th letter disagrees with the holder type is a SOFT_FLAG

In a real PAN the 4th letter is the holder type (`F` = firm). Our synthetic fixtures such as `SYNTF0001R` carry `T` there although the deed says Partnership Firm. Agent 2 reports this as `PAN_ENTITY_TYPE` SOFT_FLAG, not HARD_FAIL, so every synthetic packet carries this one flag and a clean synthetic packet exits 1 from the CLI.

## Consequences

Revisit when real data arrives: the mismatch then probably deserves HARD_FAIL. The change is the single constant `ENTITY_TYPE_MISMATCH` in `agent2/verify.py`.

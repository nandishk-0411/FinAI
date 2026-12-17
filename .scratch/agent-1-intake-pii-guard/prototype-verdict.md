# Agent 1 inspector prototype: verdict

Status: resolved.

## Question
How should a Branch Officer inspect Agent 1's sanitized packet?

## Verdict
Variant A, document cards, is the reference UI shape for Agent 1.

- **Left:** the list of Documents, each with its status and page statuses.
- **Right:** the selected Document's fields, with value, field status and citation. Above it: the redaction summary and any warnings (UNREADABLE_NEEDS_RESCAN, REDACTION_FAILED, SUSPECTED_INJECTION).

Variants B (field ledger) and C (citation trail) are not kept.

## Officer verification of a value
The sanitized packet does not store page text (Q16 holds). To verify a value, the officer opens the original source file from its citation: `{source_file, page, line}` or `{source_file, page, json_pointer}`. The UI should open or jump to that source file when the citation is clicked.

## Where the prototype lives
- Branch: `throwaway/agent1-inspector-prototype` (commit `afde5a6`), file `prototypes/agent1-inspector/index.html`.
- Throwaway: not for main. Sample data is hand-derived from the synthetic packets, plus one labelled ILLUSTRATIVE demo. The JSON preview is hand-derived, not output of Agent 1.
- Verified: the inline script parses, and the pane rendered variant A. Variants B and C and the switcher were not checked in a browser.

# Expo progress log
Version 0.2 | 22 December 2026

This is a planning snapshot, not an independent verification of the local fix worktree or a release sign-off. Record private incidents and credentials outside this public repo.

| Workstream | Status | Evidence / next action |
|---|---|---|
| Existing UI development baseline | Public team baseline available | Read docs/ui-dev-setup.md; do not confuse sample mode with live AI. |
| Functional correction branch | In progress (reported by developer) | Record exact active worktree, branch and commit in final baseline report. |
| Python regression suite | Developer reported 783 passed, 2 failed, 2 skipped, 1 xfail | Investigate failures individually, document skip/xfail reasons, rerun after fixes. |
| Lint/format | Reported passed prior to latest changes | Rerun on exact final commit. |
| Browser regression / build | Pending verification | Capture full actual results. |
| Privacy and RBAC acceptance | Pending independent acceptance | Use controlled synthetic test harness and private findings. |
| Agent/MCP/RAG verification | Pending acceptance | Record actual execution mode, citations and traces by capability. |
| Cloud worker + preview | Pending verification | Prove HTTPS, database/storage persistence, queue and live worker; no promotion yet. |
| Expo UX | Teammates own design and implementation; in progress (owner reported) | Their own Claude sessions integrate UI/UX effects on isolated UI branches; review PRs and coordinate integration after baseline verification. |
| Architecture infographic/docs | Planned | Whole workflow with correction loop, no invented metrics. |
| Production release | Not approved | Owner reviews evidence and preview first. |

## Open owner decisions
- Expo date and expected number of visitors.
- Professor's latest feedback; required vs proposed new features.
- Final design direction, team PRs and integration order.
- Approved worker/model infrastructure and spending limit.
- Final release approval.

## Handover
This documentation branch is separate from active functional and UI branches. Integrate only the four planning documents after reviewing existing instructions, maintaining local privacy and operational restrictions. Do not merge the entire baseline branch as a side effect.

## Entry template
- Date / milestone:
- Branch / commit / owner:
- Change summary:
- Tests run (commands, results, skipped reasons):
- Sanitized evidence references:
- Remaining risks and blockers:
- Next action and required approvals:

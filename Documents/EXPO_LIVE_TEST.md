# Live workflow test

For the owner, after PR 74 is live and the reader is updated. About 20 minutes. **Made-up papers only.** Two people are enough: use a
different browser, or a private window, for each role.

Papers: `C:\Users\Nandi\KYCBOT-demo-papers` (business: Northgate Sample Stationers). On 24 December the same files went through the real
reader on the laptop: the first invoice was flagged, the case went to an officer by itself, the corrected invoice read clean.

| Step | Who | Do | Should happen |
|---|---|---|---|
| 1 | anyone, laptop | Open the site, scroll the landing page | The 3D scenes move |
| 2 | Owner | Start application "Northgate Sample Stationers"; upload `partnership_deed.pdf` and `invoice_with_problems.png` | Both "Waiting to be read", then read within about 5 minutes |
| 3 | Owner | Wait, press Refresh | Deed "Readable and consistent"; invoice "Needs a clearer copy"; **an officer's name appears without anyone choosing it** |
| 4 | Manager | Workflow tab, "Recent assignments" | The new case, assigned automatically to one of the two credit officers |
| 5 | That officer | Notifications, then open the case | A notice about the new case |
| 6 | Officer | Documents, "View masked copy" of both | Names, numbers and addresses are covered; the original cannot be opened |
| 7 | Officer | Smart Checker | Says that quantity x rate does not match the total |
| 8 | Officer | Communication: check the draft, name the invoice, "Send to owner" | "Sent to the owner" |
| 9 | Owner | Notifications; replace **only** the invoice with `invoice_corrected.png` | "Only ... was replaced"; the deed stays at version 1; the invoice becomes "Readable and consistent" |
| 10 | Officer | Documents | The new version, with the old one under "Previous versions" |
| 11 | Officer | Decision: choose, give a reason, tick what is missing if asked, confirm | Nothing is chosen in advance; "Decision recorded" |
| 12 | Owner | Open the case | The decision, and that a person made it |
| 13 | Manager | Overview and Governance | Worker "Alive"; "History unbroken" |

Then the two old test cases. Their officer can only view cases, so: Manager, "Cases & overrides", choose `APP-cf4b0936`, a credit officer and a
reason, "Reassign case"; the same for `APP-1e441a66`. The new officer decides them. Those two are one-line text files, so "Request more
documents" or a rejection is a sensible result.

**Do not** open, reassign or run anything on `APP-de79d165` or `APP-faa6a2db`.

Checked alongside, without opening any document: readings, masked copies, notices, assignment kind, decision and audit entries for the new
case; nothing for the two blocked cases; no errors on Vercel.

**Stop and go back to the earlier version** if someone cannot sign in, an unmasked name or number is visible to an officer, a file or decision
is lost, or a blocked case is read. Slowness alone is not a reason: files wait in the queue.

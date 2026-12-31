# Corrections after review (27 December 2026)

| # | Problem found | Fix |
|---|---|---|
| 1 | The 15th Finance Commission entry was out of date. Its period ended on 31 March 2026, and the rule "at least 60% tied" no longer applies | Replaced by `fc16`, the 16th Finance Commission (2026-27 to 2030-31): ₹4,35,236 crore for rural local bodies; basic grant 80% and performance grant 20%; of the basic grant 50% untied and 50% tied to sanitation, solid waste and/or water management. Rule now checks "at least 50% tied" |
| 2 | SPMRM (Rurban Mission) was shown as active with a 60:40 split. It was discontinued on 31 March 2022 | Removed from the catalogue |
| 3 | PM-KUSUM showed an invented 50:50 split, a rule that the State must pay at least 30% (the mandatory State share was removed in November 2023), and no end date | Replaced by a checked entry: Centre pays 30%, no fixed Centre:State split, main period ended 31 March 2026 with project deadlines extended |
| 4 | SAGY was shown as 60:40 although it has no budget of its own | Split removed (shown as "No fixed split") |
| 5 | PM-Surya Ghar did not say that government buildings get no subsidy | Added from the operational guidelines, with a rule that fails if the site is a government building |
| 6 | The catalogue was described as "29 verified" although only some schemes had been checked | `verified` flag per scheme; the site shows "Sources checked" or "Not yet verified". 17 are checked |
| 7 | Many source links were bare homepages that cannot confirm a figure | Checked schemes now cite specific documents only; a test enforces this. Procedural rules that could not be matched to a source became "Confirm" reminders |
| 8 | The video and README called the audit trail "tamper-evident", but it was an ordinary table | Real hash chain (`prev_hash`, `hash`), `GET /api/audit/verify`, a "Verify audit chain" button, and tests that tamper with a row |
| 9 | Facts that could not be confirmed (a Tamil Nadu pension amount, an interest-subvention rate, selection details for Kalaignarin Kanavu Illam) | Removed |
| 10 | "76 compliance checks" counted 17 reminders | The site and video now say "58 checkable rules" |

Still open: 11 schemes are not yet verified (see README), and 25 of their 33 pathway steps cite only a homepage.

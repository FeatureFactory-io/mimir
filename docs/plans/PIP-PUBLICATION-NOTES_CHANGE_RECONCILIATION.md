# PIP publication notes
BPE-08 target approved by Denis on 2026-12-15. A reader opening Junior Edda history should be able to say what they can now do differently. The current publication service records operation labels in both narrative fields. The linked proposal retains the detailed decisions.

| Layer | Current contract and proposed revision |
|---|---|
| Journey, docs/features/user_journey.md | Act 2 covers history and MCP retrieval. Specify capability notes for PIP publications. |
| Scenarios, act-9-pips/pips-admin-review.feature | FOB-PIP-ADMIN-07/08/09/15 cover full, partial and rejected proposals and aggregate labels. Specify editable full-approval note, accepted-only partial note, no publication on full rejection. |
| Scenarios, act-2-playbooks/playbooks-versioning.feature | FOB-PLAYBOOKS-VERSIONING-12 displays descriptions. Assert a PIP note agrees with the published outcome. |
| Prototype, templates/mockups/pips/admin_review.html | Reflect note entry at finalization. |
| Dialogue map and IA, docs/ux | Same review → history navigation and existing form conventions. |
| Prior plans, PIP-ADMIN-REVIEW and GET_PLAYBOOK_VERSION_HISTORY | Keep linked PIP and existing history response fields. |
| SAO | Service owns the atomic decision and publication. Web and MCP consume persisted notes. |
| As built | PIPAdminService._describe_apply_summary joins accepted operation labels. PlaybookVersion persists the same value twice. History renders it verbatim. |

## Approved target
Use v86.0 as the editorial model. Lead with the capability added, changed or retired. Describe who uses it, how affected activities work together and what evidence or deliverable the change produces. Let the scope determine length. For full acceptance, use the accepted proposal as source material for a reviewer-editable narrative. Preserve paragraph breaks and the full approved text in both web and MCP history. On partial acceptance require wording limited to the changes actually accepted. A full rejection creates no version. Keep the underlying decisions on the PIP. Backfill the two text fields of historical operation-list entries for Junior Edda only, matching each to its linked proposal and accepted decisions. Preserve other versions and their metadata.

## Decision
Denis approved the v86-style target and requested BPE-01 implementation. The independent Edda repair is complete through v115.

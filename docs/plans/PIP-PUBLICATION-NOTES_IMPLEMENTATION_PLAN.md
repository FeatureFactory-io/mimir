# Publish PIP capability narratives

## A. Context map
| Source | Lines | Contract |
| --- | --- | --- |
| methodology/services/pip_admin_service.py | 90–133, 209–230 | Lock proposal and decisions, apply accepted rows and publish once. |
| methodology/services/pip_apply_changes_service.py | 795–829 | Major-version writer currently truncates narrative and copies it to both fields. |
| methodology/pip_views.py | 690–735 | Staff review POST delegates save/finalize and handles errors. |
| methodology/admin.py | 430–455 | Bulk action has no individual narrative input. |
| templates/playbooks/detail.html | 497–519 | History currently collapses whitespace and shows a PIP identifier as plain text. |

## B. Scope boundaries
Preserve transaction, authorization, major-version numbering, immutable audit snapshot, karma and mail behavior. No second repair of historical records. Use approved prose, escaped on output. Avoid raw proposal/change content in logs.

## C. Governing architecture
SAO Design Principles, Web UI Architecture, BDD Feature Files & UI Specifications, Data Model, MCP Interface and CI/CD Pipeline. One shared Django service controls publication. Both existing narrative columns are text fields. The existing history reader exposes change_summary.

## D. Tests
- Service integration: full acceptance with explicit multi-paragraph note longer than 500 characters persists verbatim in both fields; full acceptance with omitted note uses proposal summary with title fallback.
- Partial acceptance: require a separately authored note after accepted rows are known; blank or absent note atomically rejects finalization. Show accepted decisions as context. Changing the accepted subset invalidates the draft in the review form. No automatic copying of full proposal text into partial notes.
- Full rejection publishes no version. Unauthorized, repeated and stale submissions preserve existing guarantees. Exercise service and bulk admin with existing fixtures.
- Review POST and browser journey: edit full note, switch to a partial decision, recover validation errors with posted decisions intact, confirm and follow the PIP from history. Assert escaped markup, visible paragraph breaks, and exact full note in MCP history.
- test_publication_note_log_story_happy and test_publication_note_log_story_reject prove the beats below with pytest caplog.

## E. Log story
| Where | Beat | Trigger | Required context |
| --- | --- | --- | --- |
| Finalize service | validation | Decisions complete | Proposal ID, accepted/rejected counts |
| Narrative resolution | branch | Choose reviewer note, full-proposal default or no publication | Proposal ID and mode |
| Narrative resolution | error | Partial note missing | Proposal ID and reason |
| Version publication | exit | Version written | Proposal ID, version |

## F. MCP
Existing get_playbook history contract. No new tool, permission or response field. Verify actual reader against real stored versions.

## G. Agent proofs
Not applicable. No change to Galdr, its prompts, decisions or tool execution.

## Ordered delivery
1. Publish approved A–G plan and Lessons Learned to a GitHub issue, index it, commit docs handoff, then post the SHA and slice order.
2. Service and persistence slice: skeletons, failing integration/log tests, narrative resolution inside finalization, full-text persistence and actionable bulk-admin validation. Commit with issue reference.
3. Web slice: review and history controls, safe rendering, validation and end-to-end evidence. Run focused tests and regression suite. Commit with closing reference and publish results to issue.
4. Deliver through reviewed main, versioned release, idle deployment and promotion with expected revision. Verify deployed revision and read-only production history. Exercise write-path smoke on isolated test data before promotion.

## Lessons Learned
The old caps live in two separate methods. Changing only the history template or removing just one cap would still lose the narrative. The staff bulk action also calls the finalization service without rendering the review screen.

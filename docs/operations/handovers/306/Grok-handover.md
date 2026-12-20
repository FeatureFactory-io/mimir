# Mimir and Heimdall handover to Grok

**Decision at handover, 20 December 2026, 22:08 UTC.** Keep GitHub #306 open. Heimdall demonstrated a focused red/green regression in CodeBuild. It has yet to complete an unattended run through full checks, review, merge, deployment and verification on both reported surfaces. The owner reported 400 credits remaining. Read the existing receipts before starting another paid job. The last unchanged-main regression run finished at 22:06:58 UTC. No further run was started.

## Start with the completed main regression

AWS account 411113550285, region us-east-1. The control on unchanged main failed. Its result lists 14 failing cases, all in the unit and integration modules named test_experts_staging_saga_visual. Compare the ranking fixture and the visual verification assumptions against the released rule before spending credits on another full run. The eight passing Expert-card browser cases do not cover these 14 checks. [Final main control and exact failing cases](306-final-main-control.json)

```sh
aws codebuild batch-get-builds --region us-east-1 \
  --ids mimir-bpe09-receiver:2832afba-3fe8-4bf7-95a6-e1219f2a10f3 \
  --query 'builds[0].{status:buildStatus,phase:currentPhase,end:endTime}'
aws s3 cp \
  s3://mimir-heimdall-operations-411113550285-us-east-1/engineering/bpe09/issue-episode:306:opened/2832afba-3fe8-4bf7-95a6-e1219f2a10f3/result.json -
```

The same prefix holds `full-integrated-control.xml`. Baseline at handover was `bdb825acf8af93316a31a36783ca03fbcedb35fb`. Compare the receipt's source with current main before reusing results.

## What has actually passed

| UTC on 20 December | Observation | Evidence |
|---|---|---|
| 19:15:16 → 19:16:34 | The original #306 regression failed and then passed in CodeBuild. The broad run still had 104 failures and 61 errors. Browser tests had 92 failures and 23 errors. | [BPE-09 attempts](bpe09-306-receipts.json) |
| 20:20:17 → 20:20:24 | Focused requalification went red then green. Independent baseline checks blocked release. | [Heimdall’s receipt on #306](https://github.com/FeatureFactory-io/mimir/issues/306#issuecomment-7893882672) |
| 21:22–21:42 | Earlier maintenance landed in [#324](https://github.com/FeatureFactory-io/mimir/pull/324), [#325](https://github.com/FeatureFactory-io/mimir/pull/325), [#326](https://github.com/FeatureFactory-io/mimir/pull/326) and [#327](https://github.com/FeatureFactory-io/mimir/pull/327). Seven remaining backend cases passed in isolation. Two real first-click UI journeys passed before #327 merged. These were assisted maintenance runs. | [Maintenance evidence and versioned S3 references](306-suite-maintenance-receipts.json) |
| 21:51:09 | All 12 graph cases passed on unchanged code in an isolated diagnostic run. The earlier graph failures remain intermittent. This result does not establish a database-lock diagnosis. | Engineering build `b2cc20c5-4400-43dd-82ca-e112389cac30`, object `maintenance-result.json` |
| 21:52:28 | Eight Expert-card cases passed. Independent review accepted the corrected ranking and primary-category assertions. The patch had not landed. | [Review and exact cases](306-ranking-receipt.json) · [Heimdall’s patch (gzip)](306-heimdall-ranking.patch.gz) |
| 22:02:52 | The sidebar candidate passed 11 checks, but the reviewer rejected it. Earlier attempts observed the graph toggle intercepting the sidebar click. The last attempt moved focus and did not prove the sidebar had finished collapsing. | [Review decision](306-sidebar-review.json) · engineering build `a7976222-9644-4f1a-9070-f689c455358d` |

Engineering receipts reside under `s3://mimir-heimdall-operations-411113550285-us-east-1/engineering/qualification/issue-episode:306:opened/<build-uuid>/`. For the sidebar run, inspect `contracts-red.xml`, `layout-after-1.xml` through `layout-after-3.xml`, `tested-3.patch` and `review-3.json` together.

## Resume #306 through Heimdall

1. Reconcile the completed control with the last partial browser rerun (86 passed, 24 failed, 5 errors across 115 previously failing cases). Those counts predate #327. Group remaining cases by failing assertion on the same revision. Run a named failing cohort in the real runner before commissioning a change.
2. Use the published layout rule. The **centre of the collapsed graph toggle** belongs 10 CSS px from the Content Browser container's left edge. Keep the global sidebar. Confirm expanded and collapsed states explicitly and wait for the actual transition to settle. Exercise ordinary pointer clicks from the failing state. If one control covers the other on unchanged code, give Heimdall that product defect with its own regression. The reviewer requires both controls to remain visible and reachable. [Published UI guideline](https://github.com/FeatureFactory-io/mimir/blob/4ee39454ec02305d5012fefba500fba887551190/docs/ux/IA_guidelines.md#L830)
3. Repair the fixture owner's publication workflow. The connected GitHub integration returned HTTP 403 when creating the ranking branch. The ordinary BPE-09 publisher requires both application code and regression tests and excludes the ranking fixture path. Preserve that gate. Provision and exercise a supported fixture-maintenance publication path using the intended workload identity, reviewed digest, allowed paths and checked base. Reuse the reviewed ranking patch if its base and qualification still match. An operator injecting a build specification into a credential-bearing job cannot qualify unattended publication.
4. After the prerequisites are merged and the required baseline suites pass, commission the integrated controller revision through the project's reviewed deployment path. Check the receiver, bug verifier and issue-custody revisions. Let normal cloud reconciliation dispatch the original #306 episode in a fresh workspace. Retain its original tracker identity and previous attempts. If someone has to supply the product patch, start the engineering job manually or advance a gate, mark it assisted and repeat after correcting the workflow.
5. Require the released BPE-09 sequence. Record original issue and acceptance criteria, why coverage missed the defect, failing regression before implementation, the same regression passing, complete regression and applicable UI/E2E reports, independent review of that exact patch, PR and merge SHA, release decision, deployment run and serving revision. Keep production online and respect the established database and cutover gates.
6. Verify both user-facing surfaces on that serving revision. Open activity 739, actually press **Copy to ADE**, capture the clipboard, and resolve the links for the linked artifacts against the activity detail. Call **get_activity(739)** through MCP and compare its input/output reference IDs with the same activity's relationships. Verify other linked fields required by the original issue. Attach the actual clipboard links, returned IDs, UTC timestamps and serving SHA on #306. Close the issue only once that evidence passes.

**Production comparison before deployment.** At 21:53:48 the actual clipboard contained exactly one URL, `http://mimir.featurefactory.io/playbooks/3/workflows/173/activities/739/`. The page displayed eleven artifact links, including [Incident Investigation Record](https://mimir.featurefactory.io/artifacts/417/) and [Recovery Verification Record](https://mimir.featurefactory.io/artifacts/418/). At 21:56:14 MCP returned activity 739, workflow 173, phase 9, predecessor 738, agent 75 and skills 228, 250, 10, 32, 33, 236, 12, 265, 230, 258, 227. Input and output fields were absent. [Clipboard capture](306-latest-serving-clipboard.json) · [MCP fields and IDs](306-latest-serving-mcp.json)

## Keep the other issues in custody

| Open bug | Last confirmed state | What earns closure |
|---|---|---|
| [#203 — duplicate workflow name causes HTTP 500](https://github.com/FeatureFactory-io/mimir/issues/203) | [#204](https://github.com/FeatureFactory-io/mimir/pull/204) merged. Cloud ledger says `prior-evidence-review`. | Reconcile the merged change with the deployed revision. Verify the reported duplicate-name validation journey and capture its response and resulting state. |
| [#302 — search highlighting](https://github.com/FeatureFactory-io/mimir/issues/302) | The issue has an assignment comment. Cloud ledger says `deferred-proof-case-replaced`; the dispatcher has no resume branch for that state. | Restore normal custody, run BPE-09 and verify highlighting for both ampersands and apostrophes on the deployed search page. |
| [#306 — Copy to ADE and get_activity](https://github.com/FeatureFactory-io/mimir/issues/306) | Cloud ledger says `blocked`. | Complete the six steps above. |

[#304](https://github.com/FeatureFactory-io/mimir/issues/304) and [#317](https://github.com/FeatureFactory-io/mimir/issues/317) are production incident records. Reconcile each with its actual alarm, recovery and user journey. [#289](https://github.com/FeatureFactory-io/mimir/issues/289) tracks safe qualification of host changes. Each has its own completion condition.

## Operational scope and governance

Keep the agreed CodeBuild runtime and Heimdall's own renewable AWS and GitHub identities. Verify staging recovery and production continuity separately from the bug-fix proof. The retained [offline drill verdict](pos05-offline-recovery-verdict.json) records the original AWS grant expiring at 14:16:53 UTC and GitHub grant at 14:48:32 UTC. Read the full verdict, observations and workload readback before attributing recovery to an actor. Trace a real alert from breach through delivery, action, recovery and verified journey. [Alert and production observations](oan-131-live-receipts.json) · [Workload receipt readback](pos05-workload-receipt-readback.json)

Mimir reported PIPs **129–133 accepted**. #129 covers unattended qualification, #130 clean baseline and repair ownership, #131 independent-review evidence, #132 fixture-only publication, and #133 custody of every open bug when the drill case changes. Compare the released POS/OAN activities, including the earlier #126–128 changes, with the revision actually installed in the monitoring suite. PIP acceptance alone does not deploy code or verify behavior.

**Handover is complete when** each original bug has a verified disposition on its own issue, #306 has a fresh unattended chain through serving verification on both surfaces, and the alert claim has an independent recovery receipt. Keep blocked capabilities open with the specific gate, owner and next observable event.

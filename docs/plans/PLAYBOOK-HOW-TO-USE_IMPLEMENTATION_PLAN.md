# PLAYBOOK-HOW-TO-USE — Implementation Plan (BPE-01)

**Feature**: "How to use Playbooks?" informer on FOB-PLAYBOOKS-VIEW_PLAYBOOK-1 + Workflow Copy Prompt
**Specs**: `playbooks-view.feature` 09, 09a–09d · `act-17-copy-prompt` VIEW-12/13, SERVICE-08, GUEST-06
**Reconciliation**: `PLAYBOOK-HOW-TO-USE_CHANGE_RECONCILIATION.md`
**Mockup**: `/mockups/playbooks/how-to-use/` (+ `member/`, `collapsed/`)

## Assumption (record of decision)

Workflow becomes a Copy Prompt entity (reverses the earlier Act 17 exclusion). The reconciliation doc's open question 1 was answered implicitly by the request to implement the mockup, which already shows Workflow copy buttons. Revisit if the user says otherwise.

## A — Context Map

| file | lines | note |
|---|---|---|
| `methodology/playbook_views.py` | 410-464 | `playbook_detail` view; builds context, thin controller |
| `templates/playbooks/detail.html` | 207-352 | Overview tab: Workflows section (rows) and Metadata card (rail) |
| `methodology/workflow_views.py` | 117-175 | `workflow_detail`; add `copy_prompt_text` to context |
| `templates/workflows/detail.html` | 41-72 | header toolbar; Copy Prompt goes before Back |
| `methodology/services/copy_prompt_service.py` | 137-157, 267-268 | `build_workflow_prompt` and `map_workflow_prompts` already exist; **no template/test uses them** |
| `templates/partials/copy_prompt/{button,row_button}.html` | all | emit karma receipt attrs for authenticated users |
| `methodology/services/karma_service.py` | 105-107 | `GUI_COPY_ENTITY_TYPES` excludes `workflow` |
| `templates/mockups/playbooks/{detail_how_to_use,_how_to_use}.html` | all | mockup source (rewire) |

## B — Do-Not-Do

- No ORM in views (workflow_views.py rule): prompts come from `CopyPromptService`.
- Do **not** add `workflow` to Karma `GUI_COPY_ENTITY_TYPES` (Act 18 scope, needs its own spec). Workflow copy controls therefore omit the receipt attributes (`no_receipt=True`), otherwise authenticated clicks POST a receipt the server rejects.
- No inline-styled colours: informer uses IA §2.1 tokens, no accent stripe, no blue info state.
- No server-side persistence of the collapse choice (only `localStorage` `mm-how-to-use-collapsed`).
- Informer is not rendered on the embed fragment (`?embed=1`) nor on the Workflows/History/Settings tabs.
- Imports at module level; methods ≤ 30 lines.

## C — SAO sections that apply

- Services pattern (views thin, services shared) — `copy_prompt_service` is reused unchanged.
- FOB shell client-storage rule (SAO ~L774): one more boolean key `mm-how-to-use-collapsed`; add one sentence.

## D — Tests to Create

| id | file | asserts |
|---|---|---|
| T1 | `tests/unit/test_copy_prompt_service.py` | `build_workflow_prompt` names workflow + playbook, lists activity names in order, omits guidance (SERVICE-08) |
| T2 | `tests/integration/test_playbook_how_to_use.py` | guest: informer present, heading, 3 steps with `/auth/user/register/`, `/auth/user/profile/`, `/#mcp-config` hrefs (09a) |
| T3 | same | signed-in: 2 steps, no Register (09b) |
| T4 | same | informer is the node directly before `metadata-section` and inside `#overview` only (09, 09d) |
| T5 | same | `?embed=1` has no informer (09d) |
| T6 | same | toggle control + `aria-expanded` rendered; specimen button is `aria-hidden`; tooltip text exact (09, 09c server half) |
| T7 | same | workflow rows in `workflows-section` each have `copy-prompt-btn-workflow-<pk>` + hidden textarea with prompt text; guest sees them (VIEW-12, GUEST-06) |
| T8 | same | workflow copy controls carry **no** `data-copy-receipt-*` attributes even when authenticated |
| T9 | `tests/integration/test_workflow_copy_prompt.py` | workflow detail header has `copy-prompt-btn` + `copy-prompt-text-workflow-<pk>`; before Back (VIEW-13) |
| T10 | both integration files | `test_*_log_story_happy` (Section E) |
| T11 | `tests/e2e/test_playbook_how_to_use.py` | collapse persists across page loads via localStorage (09c) — Playwright, run with `make test-e2e` |

## E — Log Story Script

| Where | Beat | Trigger | Must include |
|---|---|---|---|
| `playbook_detail` | branch | informer variant chosen | `informer variant=guest|member`, `playbook=<pk>` |
| `playbook_detail` | processing | workflow prompts attached | `workflow copy prompts attached count=<n>`, `playbook=<pk>` |
| `workflow_detail` | processing | prompt built | `workflow copy prompt built workflow=<pk>` |

## F — MCP Tools to Expose

Not applicable — web UI only; MCP already exposes playbook/workflow reads.

## H — Mockup Graduation Plan

| Screen | Mockup source | Production target | Strategy | node |
|---|---|---|---|---|
| Playbook Overview informer | `templates/mockups/playbooks/_how_to_use.html` | `templates/playbooks/_how_to_use.html` (included from `detail.html`) | rewire | N2 |
| Workflow rows copy | `detail_how_to_use.html` (workflows-section) | `templates/playbooks/detail.html` | rewire | N2 |
| Workflow VIEW header | — (spec VIEW-13) | `templates/workflows/detail.html` | greenfield | N3 |

Mockup files stay as design reference.

## Feature Execution Graph

```mermaid
graph LR
  N1[N1 BPE-02 backend + service test] --> N2[N2 BPE-03 playbook informer + rows]
  N1 --> N3[N3 BPE-03 workflow header]
  N2 --> N4[N4 BPE-04 acceptance tests]
  N3 --> N4
  N4 --> N5[N5 BPE-05 e2e]
  N5 --> N6[N6 BPE-06 DoD]
```

<!-- FEATURE_EXECUTION_GRAPH -->
```yaml
feature_execution_graph:
  - id: N1
    bpe: BPE-02
    footprint: [methodology/playbook_views.py, methodology/workflow_views.py, templates/partials/copy_prompt/button.html, templates/partials/copy_prompt/row_button.html]
    tests: [tests/unit/test_copy_prompt_service.py]
    gate: {command: "pytest tests/unit/test_copy_prompt_service.py -q"}
  - id: N2
    bpe: BPE-03
    deps: [N1]
    graduate_strategy: rewire
    mockup_source: templates/mockups/playbooks/_how_to_use.html
    production_template: templates/playbooks/_how_to_use.html
    footprint: [templates/playbooks/detail.html, templates/playbooks/_how_to_use.html, static/css/mimir-app.css, static/js/how_to_use.js]
    gate: {command: "pytest tests/integration/test_playbook_how_to_use.py -q"}
  - id: N3
    bpe: BPE-03
    deps: [N1]
    footprint: [templates/workflows/detail.html]
    gate: {command: "pytest tests/integration/test_workflow_copy_prompt.py -q"}
  - id: N4
    bpe: BPE-04
    deps: [N2, N3]
    gate: {command: "pytest tests/integration/test_playbook_how_to_use.py tests/integration/test_workflow_copy_prompt.py tests/integration/test_copy_prompt.py -q"}
  - id: N5
    bpe: BPE-05
    deps: [N4]
    footprint: [tests/e2e/test_playbook_how_to_use.py]
    gate: {command: "pytest tests/e2e/test_playbook_how_to_use.py -q"}
  - id: N6
    bpe: BPE-06
    deps: [N5]
    gate: {command: "pytest tests/unit tests/integration -q"}
```
<!-- /FEATURE_EXECUTION_GRAPH -->

## Lessons Learned

- ESM-06 guidance gave a bare template and the IA §7 icon rule contradicted §1; both caused a first mockup that ignored production conventions. Fixed IA §7.
- `CopyPromptService.build_workflow_prompt` existed untested and unwired: Act 17 had excluded Workflow in the spec while the code anticipated it.
- Karma receipts are keyed to an entity allow-list; any new Copy Prompt entity must either join it or opt out (`no_receipt`).

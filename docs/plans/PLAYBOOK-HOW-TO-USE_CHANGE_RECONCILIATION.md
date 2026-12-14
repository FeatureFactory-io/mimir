# PLAYBOOK-HOW-TO-USE — Change Reconciliation (BPE-08)

**Status**: IMPLEMENTED per `PLAYBOOK-HOW-TO-USE_IMPLEMENTATION_PLAN.md`; Workflow Copy Prompt assumed approved (see plan). screen-flow.drawio edges still pending.
**Screen**: FOB-PLAYBOOKS-VIEW_PLAYBOOK-1 (Overview tab)

## Trigger

Add a "How to use Playbooks?" informer to View Playbook, above the Metadata card. It explains two ways to use playbooks:
(1) copy an Activity or Workflow into your ADE prompt; (2) register → get API token → connect MCP, then read every playbook you have access to.

## Reconciliation matrix

| Layer | Source | Current state | Drift? | Resolution (in place) |
|---|---|---|---|---|
| User journey | `docs/features/user_journey.md` VIEW_PLAYBOOK-1, Act 17 | Overview has Quick Stats, Metadata, Workflows; no informer. Act 17 lists Workflow as **out of scope** for Copy Prompt | **Y** | Informer added to Overview layout; Workflow moved into Act 17 entity types |
| Scenarios | `playbooks-view.feature` | No informer scenarios | **Y** | Added 09, 09a–09d |
| Scenarios | `act-17-copy-prompt/*.feature` | No Workflow Copy Prompt anywhere | **Y** | Added VIEW-12, VIEW-13, SERVICE-08, GUEST-06 |
| Mockups | `/mockups/playbooks/how-to-use/` (+ `member/`, `collapsed/`) | None existed | **Y** | Added; Workflow row copy buttons shown |
| Screen flow | `screen-flow.drawio` | No edges from VIEW_PLAYBOOK-1 to Register / Profile / Home#mcp-config | **Y (not yet edited)** | Needs 3 edges; drawio is edited element-by-element, pending approval |
| IA guidelines | `IA_guidelines.md` §3.7.1 + Copy Prompt rule + §7 | Copy Prompt "not Workflow"; §7 titled Font Awesome *Free* while §1 and `base.html` use *Pro* | **Y** | Workflow exception; new §5.2 Informer callout; §7 corrected to Pro |
| Prior plan | `docs/plans/` | No plan for this | N | — |
| Architecture | `SAO.md` | Client storage limited to `mm-sidebar-collapsed`; no Copy Prompt Workflow mention | **Minor** | New `mm-how-to-use-collapsed` boolean; SAO line to extend on approval |
| As-built | `templates/playbooks/detail.html`, `copy_prompt_service.py` | Metadata at line ~344, no informer. `CopyPromptService.build_workflow_prompt` **already exists** but is wired to no template or test | **Y** | Backend half exists; needs template wiring (BPE-03) and tests (BPE-04) |

## Key finding

The informer promises "copy a Workflow", but Act 17 and the IA guidelines deliberately excluded Workflow from Copy Prompt. Approving this change reverses that decision. The specs above are revised accordingly.

## Spec diffs (files)

- `docs/features/user_journey.md` — VIEW_PLAYBOOK-1 Overview; Act 17 scope
- `docs/features/act-2-playbooks/playbooks-view.feature` — 09, 09a–09d
- `docs/features/act-17-copy-prompt/copy-prompt-{view,service,guest}.feature` — VIEW-12/13, SERVICE-08, GUEST-06
- `docs/ux/IA_guidelines.md` — Copy Prompt rule; Playbook collection row
- Mockups: `mockups/playbook_how_to_use_views.py`, `templates/mockups/playbooks/{detail_how_to_use,_how_to_use}.html`, `mockups/urls.py`

## Approved informer text

Heading: **How to use Playbooks?**
Intro: Two ways to put a playbook to work in your AI development environment (ADE):
1. **Copy and paste** — Use Copy Prompt on any Activity or Workflow and paste it into your ADE prompt. No account needed.
2. **Connect via MCP** — Your assistant reads every playbook you have access to; nothing to copy.
   Guest: Register (skip if you have an account) → API token → Connect your MCP. Signed-in: API token → Connect your MCP.

## Open questions

1. **Workflow Copy Prompt** — confirm reversal of Act 17 (Workflow in scope) on the Workflow VIEW header and Overview rows? Fallback: text says "Activity" only; revert VIEW-12/13, SERVICE-08, GUEST-06 and the IA/journey Act 17 edits.
2. Confirm "playbook" (not "workbook") in the text.
3. Confirm collapsible + remembered per browser, and shorter steps for signed-in users.
4. Playbook-list **cards** and Content Browser embed: no informer (assumed).

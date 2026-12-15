# WORKFLOW-PROMPT-URLS — Change Reconciliation (BPE-08)

**Status**: Implemented on direct instruction ("process per BPE-08 and implement").
**Screens**: FOB-COPY-PROMPT-VIEW-12/13, FOB-COPY-PROMPT-SERVICE-08, FOB-COPY-PROMPT-GUEST-06

## Trigger

The Workflow Copy Prompt lists activity names only. An AI assistant pasted that text cannot open the
workflow or its activities. The prompt must carry the **exact absolute URL** of the Workflow and of
each Activity, e.g. `- Define User Journey: https://host/playbooks/3/workflows/8/activities/95/`.

## Reconciliation matrix

| Layer | Source | Current state | Drift? | Resolution (in place) |
|---|---|---|---|---|
| User journey | `user_journey.md` Act 17 | "prompt = description + ordered activity names" | **Y** | Names + absolute URLs of workflow and activities |
| Scenarios | `copy-prompt-service.feature` SERVICE-08 | Names only | **Y** | SERVICE-08 revised; SERVICE-09 added (URL per activity, absolute, nested path) |
| Scenarios | `copy-prompt-view.feature` VIEW-12/13 | Clipboard = SERVICE-08 prompt | N | Unchanged, inherits |
| Mockups | how-to-use mockup | Shows copy buttons only | N | Unchanged |
| Screen flow | `screen-flow.drawio` | No prompt content | N | — |
| IA guidelines | `IA_guidelines.md` | No prompt-text rules | N | — |
| Architecture | `SAO.md` | Services must not know about requests | **Minor** | Service takes `base_url` as a parameter; views pass `request.build_absolute_uri("/")`. No SAO change |
| As-built | `copy_prompt_service.build_workflow_prompt`, 2 call sites | No URLs | **Y** | See implementation |

## Decisions (made on the user's behalf, easy to reverse)

- URLs are **absolute**, built from the request host, so they work wherever the prompt is pasted and
  are correct on localhost, staging and prod.
- URLs are the canonical web pages `workflow_detail` / `activity_detail` (nested under the playbook).
- **Workflow and Activity** prompts carry URLs (Activity added on a follow-up instruction, SERVICE-10). Skill/Agent/Rule/Artifact/PIP prompts are untouched (not requested).
- Guests: the URL is emitted for public playbooks only if the playbook is already visible to them,
  which the existing Copy Prompt visibility rules guarantee; no new exposure.

## Open question

Should Skill, Agent, Rule, Artifact and PIP prompts get URLs too? Not done; say the word.

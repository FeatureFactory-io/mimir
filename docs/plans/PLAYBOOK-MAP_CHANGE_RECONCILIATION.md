# Change Reconciliation: Playbook Map

**Feature ref:** PLAYBOOK-MAP
**Screen ID:** FOB-PLAYBOOKS-VIEW_MAP-1
**BPE activity:** BPE-08 Process Change Request
**Status:** Awaiting user approval of target state (no product code in this activity)

---

## Trigger summary

A view for planning a phase: which activities to perform and which artifacts to create. Phases are
rows, workflows are columns, cards are Activities or Artifacts (switch), arrows show the flow of work.
It should also let a person check whether the work connects and find orphans. Inspired by the RUP
discipline/phase workbench and classic swimlane process diagrams.

### Decisions from the discussion

| Question | Decision |
|----------|----------|
| Does a workflow span several phases? | Depends on the playbook. One phase per workflow is common; the grid must handle both. |
| Replace the Content Browser? | Not yet. It stays as is. The Map is a new screen intended to replace it later. |

## Evidence (local `mimir.db`, FeatureFactory v14)

| Finding | Consequence |
|---------|-------------|
| 77 activities, 4 with a predecessor; predecessors cannot cross workflows | Links must come mainly from artifacts |
| Artifacts give 124 activity-to-activity links, 70 across workflows | Drawing all links at once is unreadable; draw on selection |
| 28 artifacts, 61 artifact-to-artifact links | The Artifacts view is readable |
| Each workflow sits in one phase | The grid reads as a staircase |
| Operations and Incident Response have no activities | Empty rows must be handled |
| Content Browser graph copies each artifact per activity and adds edges from list order | The Map needs its own data builder |

## Reconciliation matrix

| Layer | Source | State before | Drift? | Change |
|-------|--------|--------------|--------|--------|
| User journey | `docs/features/user_journey.md` | Act 15 Content Browser only | **Y** | Added Act 19 |
| Scenarios | `docs/features/act-19-playbook-map/` | None | **Y** | `playbook-map.feature`, 15 scenarios |
| Mockups | `templates/mockups/playbook_map/` | None | **Y** | `/mockups/playbook-map/` (ESM-06) |
| Screen flow | `docs/ux/2_dialogue-maps/screen-flow.drawio` | Neither browser view shown | **Y** | New page "Playbook Map" |
| IA guidelines | `docs/ux/IA_guidelines.md` | No grid-map pattern | **Y** | Added §5.4 Phase × workflow grid |
| Prior plan | `docs/plans/` | None for the Map | Gap | Plan Feature after approval |
| Architecture | `SAO.md`, ADR-001 | Cytoscape for `/browser/`; Graphviz for static diagrams | **Y** | Added SAO note: HTML grid + SVG overlay. ADR-001 unchanged |
| As-built | `browser_views.py`, `_build_playbook_graph` | No map view | **Y** | Deferred to implementation |

## Proposed target state

- Route `/playbooks/<pk>/map/`; button **[Playbook Map]** beside **[Content Browser]**.
- Behaviour as specified in the feature file.
- One service computes grid, links and findings, so an MCP tool can reuse it later.
- Django template for the grid; small plain JavaScript for selection and arrows. No Cytoscape.
- No model change, no migration.

### Suggested delivery slices

1. Grid with the Activities / Artifacts switch (VIEW_MAP-01 to 05, 13 to 15)
2. Phase focus and planning sheet (VIEW_MAP-06, 07)
3. Selection, arrows, detail (VIEW_MAP-08, 09, 12)
4. Needs attention (VIEW_MAP-10, 11)

### Out of scope for this version

Role (agent) swimlanes, decisions and forks, editing from the map, progress tracking, MCP tool,
retiring the Content Browser.

## Open questions

| # | Question | Assumed until answered |
|---|----------|------------------------|
| 1 | In phase focus, collapse the other phases, or keep them visible? | Collapse |
| 2 | Should the planning sheet be exportable (Markdown, Copy Prompt)? | Not in this version |
| 3 | Is an artifact nobody consumes a problem, or can it be a final deliverable? | Listed as a finding |
| 4 | Activities cross-listed in a second workflow: show twice? | Show once, in the primary workflow |
| 5 | "Artifact X feeds Y" assumes every input of an activity contributes to every output. Acceptable? | Yes, but see note below |

Note on question 5: the mockup shows "Feature File Template" as derived from "User Journey", because one activity
consumes the journey and produces the template. Templates may need to be excluded from artifact-to-artifact links.

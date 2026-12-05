# Change Reconciliation: Experts MCP read tools

**Feature ref:** EXPERTS-MCP
**BPE activity:** BPE-08 Process Change Request
**Approved:** 2026-12-04
**Status:** Spec slice. No application code in this document.

## Trigger

The web Experts directory has no agent API. This change adds three read-only tools. They follow the same public rules as the pages. They do not award Karma.

## Matrix

The layers agree that Experts is a web directory and that MCP is an authenticated, one-to-one wrapper over REST. None of them previously described `list_experts`, `search_experts`, or `get_expert`.

| Layer | Source | Current state | Drift? | Notes |
| --- | --- | --- | --- | --- |
| User journey | `docs/features/user_journey.md` Act 18 | Board, profile, Reach out, and Recommend. No MCP. | Gap | The request was missing. |
| Scenarios | `docs/features/act-18-experts/` and `docs/features/act-13-mcp/` | Playbooks and other entities have MCP features. Experts did not. | Gap | Written in this slice as `interact-with-experts-via-mcp.feature`. |
| Mockups and screen flow | Experts mockups and `experts-flow.drawio` | Web only. | N | A tool has no screen. |
| IA guidelines | `docs/ux/IA_guidelines.md` | Unchanged. | N | No new control. |
| Architecture | `docs/architecture/SAO.md` | FastMCP tools call REST with the token user. Anonymous MCP stays off. Reading an activity can award Karma. | Gap | These expert reads must not award Karma. |
| As-built | `mcp_integration/tools.py`, `mcp_integration/facade/tools_http.py` | Playbook tools wrap services or REST. No expert tool yet at the time of this reconciliation. | Gap | Implementation follows this spec. |

**Fast path:** not applicable.

## Approved target

Token auth only. The caller is the token user. No user-id argument. No Karma award. Someone who turned **Show me on Experts** off is absent from all three, and `get_expert` is the same not-found as the page.

- `list_experts(category="development")` returns every listed expert in that category, not the page's top five. `all` returns every listed expert. Order stays total Karma descending, then username. The web board stays capped at five.
- `search_experts(query, category="all")` returns listed experts whose display name, username, or stored public summary contains the query. Optional category uses the same values, including `all`. Not capped at five.
- `get_expert(username)` returns the public profile: name, username, Karma total, primary category, source and category rows, summary or numeric fallback, public released playbook titles, and the Recommend mailto. The email address is included only when **Share my email for Reach out** is on. When it is off, the address field is absent. Recommend's To stays empty either way.

## Close checklist

- [x] List returns everyone listed, not the top five
- [x] Email is included only when sharing is on
- [x] Reconciliation file and feature scenarios written at execution
- [x] No tool code in this spec slice

# Experts category membership change

Trigger: a contributor's profile shows Data Science karma while the Data Science directory says there are no experts. Denis requested that credited contributors appear in each category in which they have positive karma, followed by a BPE-09 fix.

| Layer | Source | Change |
| --- | --- | --- |
| Journey | `docs/features/user_journey.md`, FOB-EXPERTS-LIST+FIND-1 | Include each positive credited category; retain overall Karma ordering and primary badge. |
| Scenarios | `docs/features/act-18-experts/experts-list.feature` | Replace the secondary-category exclusion with an inclusion example. |
| Mockup | `mockups/experts_views.py`, `templates/mockups/experts/` | Align fixture filtering and default; no navigation or layout change. |
| Screen flow | `docs/ux/2_dialogue-maps/experts-flow.dot` | Unchanged: same screens and links. |
| IA | `docs/ux/IA_guidelines.md` | Existing card and privacy presentation remains unchanged. |
| Prior plan | `docs/plans/iterations/experts/S03-experts-list-03.md` | Historical primary-only contract is superseded by this request. |
| Architecture | `docs/architecture/SAO.md` | Update membership rule; preserve total ranking, listing preference and private content boundaries. |
| As built | `methodology/services/experts_service.py` | Web and MCP currently filter by primary category; repair both. |

The award ledger and public profile aggregate remain unchanged. A positive category subtotal establishes membership, regardless of the primary badge. It does not reveal a private playbook title or imply that a public playbook exists. The All category remains the default and ordering stays total Karma descending, username ascending.

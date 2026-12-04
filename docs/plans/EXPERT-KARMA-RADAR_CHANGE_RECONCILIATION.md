# Change Reconciliation: Karma radar charts on the profile

**Feature ref:** EXPERT-KARMA-RADAR
**BPE activity:** BPE-08 Process Change Request
**Date:** 2026-12-04
**Status:** Reconciled. Awaiting approval to close. No production template change in this activity.

**Screens:** FOB-EXPERT-VIEW-1, FOB-PROFILE-VIEW-1

---

## Trigger

Replace the profile Karma table and category list with two radar charts from one shared include.

1. **How they contribute** on the public profile. **How you contribute** on My profile.
2. **Where they contribute** on the public profile. **Where you contribute** on My profile.

Spoke labels and amounts stay as they are. Released playbooks, PIP contributions, Consumption, and Learning stay four separate spokes. Category spokes stay the category names that already have points. The experts list is unchanged. The ledger is unchanged. Authoring, Field Improver, and Builder are not headings or spoke names. Consumption and Learning are not combined.

The chart fills the card. Amounts sit on the spokes. Spoke names are one line under the chart, in spoke order, starting at the top and going clockwise. The outer ring is the largest amount on that chart. Shorter spokes are drawn long enough to stay separate. The printed amounts are the ledger figures.

## Reconciliation matrix

| Layer | Source | Agreed target | Drift left? | Notes |
|-------|--------|---------------|-------------|-------|
| User journey | `docs/features/user_journey.md` FOB-EXPERT-VIEW-1, FOB-PROFILE-VIEW-1 | Both screens name the charts and keep Maria’s figures: 5,000 / 1,600 / 1,200 / 400 and Design 7,200 / Development 1,000. | **N** | Picture rules are in the public-profile section. My profile uses the you-headings. |
| Scenarios | `experts-view.feature` EXPERTS-VIEW-02, `experts-profile.feature` EXPERTS-PROFILE-03 | Same spoke labels and amounts. | **N** | Gherkin does not name the headings and does not require a table. Headings live in the journey, IA, and mockup. |
| Mockups | `templates/mockups/experts/_karma_radar.html`, `_breakdown.html` | One include, two instances, agreed headings and picture. | **N** | `/mockups/experts/sreed/` and `/mockups/experts/profile/`. DEBUG only. |
| Screen flow | `docs/ux/2_dialogue-maps/experts-flow.dot`, `.svg` | No new screen and no new edge. Profile nodes name the charts. | **N** | `experts-flow.drawio` keeps screen IDs only. Navigation is unchanged. |
| IA guidelines | `docs/ux/IA_guidelines.md` §11 | Recipe rows and the display contract use the four headings and the picture rules. | **N** | Experts list excluded. |
| Prior plan | `docs/plans/iterations/experts/S12`, `S18` and the copied issue records | Historical certification of a source table and a category list. | **Y** | Left as history. Plan Feature updates the production assertions. Those files are not rewritten here. |
| Architecture | `docs/architecture/SAO.md` Experts web delivery | Two instances of one radar include. Four ledger source kinds stay. | **N** | Award rules are untouched. |
| As-built | `templates/experts/_breakdown.html` and the profile tests | Production still renders a table and a `<dl>`. Tests require that structure. | **Y** | Intentional. This activity does not implement production. |

**Fast path:** not applicable. The picture changes on two screens. The numbers do not. As-built still differs until a later Plan Feature.

## In-place revisions

- `docs/features/user_journey.md` — headings, Maria’s figures, and the picture rules.
- `docs/ux/IA_guidelines.md` §11 — recipe rows and the display contract.
- `docs/architecture/SAO.md` — presentation sentence only.
- `docs/ux/2_dialogue-maps/experts-flow.dot` and `.svg` — public profile and My profile labels.
- `templates/mockups/experts/_karma_radar.html` — the one include.
- `templates/mockups/experts/_breakdown.html` — the two call sites.
- `templates/mockups/experts/own_profile.html` — you-headings.
- `mockups/experts_views.py` — plot geometry for the same rows the table used.
- Feature files — not edited.

## Mockup

- Public profile: `/mockups/experts/sreed/` — How they contribute; Where they contribute (Design 13,900, Development 1,500).
- My profile: `/mockups/experts/profile/` — How you contribute; Where you contribute (Maria’s 8,200 contract).

## Open questions

None.

## Approval checklist

- [x] Two charts only, one include (2026-12-04)
- [x] Headings: How they contribute / Where they contribute; My profile uses you (2026-12-04)
- [x] Spoke labels and amounts unchanged (2026-12-04)
- [x] Chart fills the card; amounts on the spokes; names on one line under the chart (2026-12-04)
- [x] Public expert profile and My profile; experts list unchanged (2026-12-04)
- [x] Production template waits for Plan Feature (2026-12-04)
- [ ] Close this reconciliation

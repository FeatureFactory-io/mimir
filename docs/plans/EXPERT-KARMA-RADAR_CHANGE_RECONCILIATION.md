# Change Reconciliation: Karma radar charts on the profile

**Feature ref:** EXPERT-KARMA-RADAR
**BPE activity:** BPE-08 Process Change Request
**Status:** Proposed. Mockup is ready for review. No production template change in this activity.

---

## Trigger summary

On the profile, show Karma as a spider/radar chart instead of a table. One shared include is used twice, and only twice:

1. **How they contribute** (on My profile: **How you contribute**)
2. **Where they contribute** (on My profile: **Where you contribute**)

Nothing else changes. The same labels and the same amounts stay. Released playbooks, PIP contributions, Consumption, and Learning remain four separate spokes. Category spokes stay Design, Development, and the other categories that already have points. The experts list is unchanged. The ledger is unchanged.

The role names Authoring, Field Improver, and Builder are not shown. Consumption and Learning are not combined.

## Reconciliation matrix

| Layer | Source | Current state | Drift? | Notes |
|-------|--------|---------------|--------|-------|
| User journey | `docs/features/user_journey.md` FOB-EXPERT-VIEW-1, FOB-PROFILE-VIEW-1 | Source rows and category subtotals were described as rows. Amounts: Maria 5,000 / 1,600 / 1,200 / 400 and Design 7,200 / Development 1,000. | **Y** | Same amounts. Both profile screens now say two radar charts from one include. |
| Scenarios | `docs/features/act-18-experts/experts-view.feature`, `experts-profile.feature` | EXPERTS-VIEW-02 and EXPERTS-PROFILE-03 still require those labels and amounts. | **N** | Gherkin does not require a table. Amounts and labels stay. |
| Mockups | `templates/mockups/experts/_breakdown.html` | Source table and category definition list. | **Y** | Replaced by two includes of `_karma_radar.html`. |
| Screen flow | `docs/ux/2_dialogue-maps/experts-flow.dot` | Own-profile node said “four source rows”. Navigation is unchanged. | **Y** | Node text now says the same figures are two radars. No new screen and no new edge. |
| IA guidelines | `docs/ux/IA_guidelines.md` §11 | Rail recipe named a score-source breakdown and source rows. | **Y** | Rail recipe now names the two radar charts. Labels and amounts unchanged. List page excluded. |
| Prior plan | `docs/plans/iterations/experts/S12`, `S18` | Planned and certified a source table and a category list. | **Y** | Historical records. Not rewritten. A later Plan Feature updates the production assertions. |
| Architecture | `docs/architecture/SAO.md` Experts web delivery | Profiles expose the approved totals. No chart was specified. | **Y** | One sentence: two instances of one radar include; four source kinds stay. |
| As-built | `templates/experts/_breakdown.html`, profile and public detail tests | Production still renders a table and a `<dl>`. Tests require that structure. | **Y** | Left in place. This activity does not implement production. |

**Fast path:** not applicable. The picture changes on two screens. The numbers do not.

## Proposed spec diffs

- `docs/features/user_journey.md` — FOB-EXPERT-VIEW-1 and FOB-PROFILE-VIEW-1 describe two radar charts. Maria’s figures are unchanged.
- `docs/ux/IA_guidelines.md` §11 — the profile rail uses one include twice. The experts list does not.
- `docs/architecture/SAO.md` — presentation sentence only. Award rules are untouched.
- `docs/ux/2_dialogue-maps/experts-flow.dot` and `.svg` — own-profile label only.
- `templates/mockups/experts/_karma_radar.html` — the one include.
- `templates/mockups/experts/_breakdown.html` — the two call sites.
- `mockups/experts_views.py` — plot geometry for the same rows the table used.
- Feature files — not edited.

## Mockup

DEBUG-only, same shell and banner.

- Public profile: `/mockups/experts/sreed/` (Sofia: Design 13,900, Development 1,500, the four sources).
- Own profile: `/mockups/experts/profile/` (Maria: the same 8,200 contract).

Each chart is a card. The largest amount in that chart reaches the outer ring. Spoke labels are the existing names, with the existing formatted amount. The two sections stay separate.

## Open questions

None. The follow-up fixed the scope: two charts, same information, profile only.

## Approval checklist

- [ ] Two charts only, one include
- [ ] Source spokes stay Released playbooks, PIP contributions, Consumption, Learning
- [ ] Category spokes stay the existing category names and amounts
- [ ] Public expert profile and My profile; experts list unchanged
- [ ] Production template waits for a separate Plan Feature

# Change Reconciliation: Experts board visibility and contact sharing

**Feature ref:** EXPERTS-PRIVACY
**BPE activity:** BPE-08 Process Change Request
**Status:** Approved 2026-12-04. Canonical specs updated. No application code in this activity.
**Branch:** `iteration/experts-replay`

## Trigger

Two owner-controlled choices for people who already earn Karma:

1. Unvolunteer from the Experts board. Karma still accrues. The person does not appear on Experts.
2. Hide email. The person still appears on Experts. **Reach out** is disabled and explains that the expert chose not to share contact information.

## Affected screens

| Screen ID | What changes |
| --- | --- |
| FOB-PROFILE-VIEW-1 | Proposed home for both controls. Karma card stays. |
| FOB-EXPERTS-LIST+FIND-1 | A person who unvolunteers drops out. The next eligible person can enter the five. |
| FOB-EXPERT-VIEW-1 | Direct URL returns 404 when the owner leaves the board. |
| FOB-EXPERTS-REACH-OUT-1 | A third disabled state when email is hidden. No `mailto`. |

## Reconciliation matrix

Layers agree with each other today. The request is absent from every layer. That is new scope, not a conflict between specs.

| Layer | Source | Current state | Drift? | Notes |
| --- | --- | --- | --- | --- |
| User journey | `docs/features/user_journey.md` Act 18 | Positive Karma appears on the category board. Authenticated Reach out is `mailto:`. Guest Reach out is disabled with the sign-in sentence. Own profile shows Karma and the stored summary. No visibility or contact preference. | N | Request missing |
| Scenarios | `docs/features/act-18-experts/experts-list.feature`, `experts-reach-out.feature`, `experts-profile.feature` | EXPERTS-LIST-03 ranks by Karma and omits zero-Karma `nberg`. EXPERTS-REACH-01 gives Elena `mailto:maria.rodriguez@example.com`. EXPERTS-REACH-03 disables guest Reach out. EXPERTS-PROFILE-01 shows the Karma card only. | N | Request missing |
| Mockups | `templates/mockups/experts/list.html`, `detail.html`, `own_profile.html`, `_reach_out.html` | Same two Reach out states: mailto, or disabled guest/unavailable. Own profile has no preference controls. | N | Request missing |
| Screen flow | `docs/ux/2_dialogue-maps/experts-flow.drawio` | Reach out splits into signed-in and guest only. Own profile does not branch into board or contact choices. | N | Request missing |
| IA guidelines | `docs/ux/IA_guidelines.md` §11 | Board recipe, guest tooltip sentence, 404 for a non-expert. No owner preference. | N | Request missing |
| Prior plan | `docs/plans/iterations/ITER-20261123-experts-replay.yaml` and Act 18 scenario plans | Replay delivers discovery, mailto handoff, and Karma. Privacy choices are outside the 49 contracts. | N | New request after the replay |
| Architecture | `docs/architecture/SAO.md` Experts delta | Leaderboard selects positive totals. Reach out is an authenticated mailto. Contact context is request-local and is not part of the public projection. | N | Request missing. A preference must not put the email into the public projection. |
| As-built | `methodology/services/experts_service.py`, `expert_contact_context.py`, `templates/experts/_reach_out.html`, `ExpertProfile` | List requires `total_points > 0`. Contact states are `available`, `authentication_required`, `unavailable`. Unavailable copy is "Contact information is unavailable". `ExpertProfile` has summary fields only. | N | No preference columns |

**Fast path:** not applicable. The request changes scenarios.

## Proposed target state

Defaults preserve today's behavior. Both choices start on: listed on Experts, email shared for Reach out.

### FOB-PROFILE-VIEW-1

On the existing Karma card, two controls for the signed-in owner:

- **Show me on Experts.** Checked by default. Helper: Karma still accrues when this is off.
- **Share my email for Reach out.** Checked by default. Helper: Reach out stays disabled for everyone when this is off.

Bob still cannot open this page. Karma totals, source rows, and the summary are unchanged. Turning either control off does not delete awards or the stored paragraph.

### FOB-EXPERTS-LIST+FIND-1

Someone with the board control off is omitted the same way a zero-Karma account is omitted. Rank the remaining positive-Karma people in that primary category. The sixth eligible person can move into the five. Hiding email does not remove the card.

### FOB-EXPERT-VIEW-1 and FOB-EXPERTS-REACH-OUT-1

When email sharing is off and the person is still on the board:

- List and public detail still render.
- **Reach out** is disabled for Elena and for guest Bob.
- The control has no `href` and the HTML contains no email address.
- The focusable wrapper explains: **Expert chose not to share contact information.**
- This explanation wins over the guest sign-in sentence and over "Contact information is unavailable".

When the board control is off, the proposed public route is **404**, the same result as a missing or zero-Karma expert. That is an open question below.

Guest sign-in copy stays for a listed expert who still shares email.

## Proposed spec diffs — applied 2026-12-04

| File | Change after approval |
| --- | --- |
| `docs/features/user_journey.md` Act 18 | Own-profile controls. Board omission. Hidden-email Reach out. 404 decision once answered. |
| `docs/features/act-18-experts/experts-profile.feature` | New scenarios for both controls, defaults, and Karma unchanged. |
| `docs/features/act-18-experts/experts-list.feature` | Unvolunteered person absent; next person can enter the five. Hidden email keeps the card. |
| `docs/features/act-18-experts/experts-reach-out.feature` | Disabled Reach out, exact sentence, no mailto, for signed-in and guest viewers. |
| `docs/ux/IA_guidelines.md` §11 | Third Reach out state, new test ids, tooltip/aria rule. |
| `templates/mockups/experts/own_profile.html` and `_reach_out.html` | Controls and the hidden-email disabled button. |
| `docs/ux/2_dialogue-maps/experts-flow.drawio` | Owner choices on the profile, and a hidden-email Reach out state. |
| `docs/architecture/SAO.md` Experts delta | Preference flags on the profile. Board query excludes unvolunteered people. Contact builder grows one state. Email stays out of the public projection. |

## Open questions — answered 2026-12-04

1. `/experts/<username>/` returns 404 when **Show me on Experts** is off.
2. The Reach out sentence is **Expert chose not to share contact information.**
3. Both controls live on the own-profile Karma card and default to on.

## Close checklist

- [x] Open questions answered
- [x] Target state approved
- [x] In-place spec revisions applied
- [ ] BPE-01 planning still separate; no application code in this activity

New living scenarios are tagged `@wip` so the current Experts acceptance run does not require the unimplemented behavior: `EXPERTS-PROFILE-05`, `EXPERTS-PROFILE-06`, `EXPERTS-LIST-10`, `EXPERTS-LIST-11`, and `EXPERTS-REACH-04`.

`EXPERTS-LIST-10` in older iteration notes names a viewport check from the replay. The scenario added here is the board-privacy case.

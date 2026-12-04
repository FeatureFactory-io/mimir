# Change Reconciliation: Recommend on the public expert profile and list

**Feature ref:** EXPERT-RECOMMEND
**BPE activity:** BPE-08 Process Change Request
**Approved:** 2026-12-04
**Status:** Closed. Dialogue map updated. No product code in this activity.

---

## Trigger summary

On the experts list row (**FOB-EXPERTS-LIST+FIND-1**) and on the public expert profile (**FOB-EXPERT-VIEW-1**), **Recommend** opens the visitor’s email client. Mimir does not send the message. The list row uses that person’s name, contributions, and profile link.

Agreed mailto contract:

| Part | Value |
|------|--------|
| To | Empty. The visitor chooses the recipient. |
| Subject | `My recommendation: {First} {Last}` |
| Body | The expert’s public contributions (released work and ranks), then a link to this public profile. |
| Who | Anyone, including guests. No sign-in gate. |

**Reach out** stays a separate contact email and stays the primary button (filled, last). Guests still get the sign-in explanation on **Reach out** only.

Both surfaces use the same action row, left to right: **View profile** (outline), **Recommend** (outline), **Reach out** (`btn-primary`). A gapped toolbar (`role="toolbar"`, `gap-2`), not a joined button group. IA guidelines §3.4 and §5.3 already say this for a header toolbar. The person card is not the dense LIST+FIND table in §5.2, so these three labeled actions stay on the card instead of moving **Recommend** into a kebab. No guideline edit.

A `mailto:` link can carry this subject and body. Mail clients often truncate URLs near 2000 characters, so a very long contributions list can be cut off. That limit is accepted for this contract.

### Category filter on the experts list

The ten categories (Product, Development, Research, Design, Data Science, Creative, Business, Investment, Management, Other) are one LIST+FIND filter, not a wrapping text toolbar. IA guidelines §5.2 and the Teams browse bar (`templates/teams/browse.html`) use a single compact control:

- Label **Category** (`form-label hg-label-caps mb-1`).
- `select.form-select.form-select-sm.bg-body-secondary.border-0.rounded-2`.
- First option **All categories**, then the ten categories.
- Changing the select narrows the list immediately. No Apply button and no Clear button.

The same choices stay a dropdown on playbook create (`FOB-PLAYBOOKS-CREATE_PLAYBOOK-1`). No guideline edit.

---

## Reconciliation matrix

| Layer | Source | Current state | Drift? | Notes |
|-------|--------|---------------|--------|-------|
| User journey | `docs/features/user_journey.md` | No Experts act. | **Gap** | Left absent. Plan Feature writes it when the Experts epic is planned. |
| Scenarios | `docs/features/**/*.feature` | No `FOB-EXPERT*` scenarios. | **Gap** | Same. |
| Mockups | `templates/mockups/**` | No expert profile mockup. | **Gap** | Same. |
| Screen flow | `docs/ux/2_dialogue-maps/screen-flow.drawio` (MVP 2) | **Reach out** went to a mailto labeled External nomination. No **Recommend**. | **Y** | Applied below. |
| IA guidelines | `docs/ux/IA_guidelines.md` §3.4, §5.2, §5.3 | Header actions are a gapped toolbar. A category filter is one `form-select-sm`. | **N** | Unchanged. The experts list uses the existing filter control. |
| Prior plan | `docs/plans/` | No Experts plan. | **Gap** | BPE-01 is a later activity. |
| Architecture | `docs/architecture/SAO.md` | No expert route. No mail sender required. | **Gap** | Unchanged. A `mailto:` link needs no new route. |
| As-built | templates, views, tests | No expert profile. No `mailto:`. | **Gap** | Unchanged in this activity. |

**Fast path:** not applicable.

---

## Applied dialogue-map diff

`docs/ux/2_dialogue-maps/screen-flow.drawio`, MVP 2 diagram:

- **FOB-EXPERT-RECOMMEND-1** (`m2-recommend`), orange, under the experts list. Edges **[Recommend]** from **FOB-EXPERTS-LIST+FIND-1** and from **FOB-EXPERT-VIEW-1**.
- Box text: mailto for anyone, To empty, subject `My recommendation: Name Surname`, body contributions plus a profile link.
- State note: **Recommend** opens mailto for anyone from the list row and the profile; **Reach out** still explains sign-in. The same action order is recorded for both surfaces.
- **Reach out** mailto relabeled **Contact the expert**. It is no longer “External nomination”.
- **FOB-EXPERTS-LIST+FIND-1** label records a compact category select plus total rank.

User journey, feature files, mockups, and SAO are unchanged. Those layers have no Experts surface yet.

---

## Approval checklist

- [x] Open questions answered (2026-12-04)
- [x] **Recommend** is a second button; **Reach out** stays the contact email and the primary action
- [x] Body is the public contributions, then a link to this profile
- [x] To is empty
- [x] Guests can open **Recommend**
- [x] Dialogue-map note applied
- [x] Same **Recommend** action on the experts list row (2026-12-04)
- [x] Category filter is one compact `form-select-sm` (2026-12-04)
- [x] No code in this activity

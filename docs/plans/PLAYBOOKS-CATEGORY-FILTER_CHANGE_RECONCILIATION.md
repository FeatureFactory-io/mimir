# Change Reconciliation: Category filter on Playbooks list

**Feature ref:** PLAYBOOKS-CATEGORY-FILTER  
**Screen ID:** FOB-PLAYBOOKS-LIST+FIND-1 (also guest browse on `/playbooks/`)  
**BPE activity:** BPE-08 Process Change Request  
**Status:** Awaiting user approval of target state (no product code in this activity)

---

## Trigger summary

Add the same **Category** filter used on **Experts** (`FOB-EXPERTS-LIST+FIND-1`) to the **Playbooks** list: a compact pill row — **All categories**, then the ten playbook categories from `Playbook.CATEGORY_CHOICES` — that narrows the card grid immediately via `?category=`.

---

## Reconciliation matrix

| Layer | Source | Current state | Drift? | Notes |
|-------|--------|---------------|--------|-------|
| User journey | `docs/features/user_journey.md` § FOB-PLAYBOOKS-LIST+FIND-1 | Card grid; mentions search/filter in prose; **no category pill bar** described | **Y** | Needs category pill row + empty-category copy |
| Scenarios | `docs/features/act-2-playbooks/playbooks-list-find.feature` LIST+FIND-07 | Category filter as **dropdown** + filter badge `"Category: Design"` | **Y** | Align to Experts **pills**; drop badge wording or redefine as active pill |
| Guest browse | `docs/features/act-2-playbooks/playbooks-guest-browse.feature` | Guest list has no category control | **Y** | Same pills for guests on released-public set |
| Mockups | `templates/mockups/playbooks/list.html` | `/mockups/playbooks/` with Experts pills + card grid | **N** (filled) | ESM-06 design reference; inventory linked |
| Screen flow | `docs/ux/2_dialogue-maps/screen-flow.drawio` | LIST+FIND entry; no category query note | **Y** | Note `?category=` on playbooks list |
| IA guidelines | `docs/ux/IA_guidelines.md` | Playbooks = book-card grid (not table). LIST+FIND filters elsewhere use `form-select-sm`. Experts uses **compact category pills** | **Y** | Explicit exception: Playbooks list reuses Experts pill pattern (same as EXPERT-RECOMMEND reconciliation) |
| Prior plan | `docs/plans/` | No playbooks category-filter plan | **Gap** | BPE-01 after approval |
| Architecture | `docs/architecture/SAO.md` | Categories on Playbook; no list-filter constraint | **N** | Query param only; no new service domain |
| As-built | `playbook_views.playbook_list`, `templates/playbooks/list.html` | No category query; no pill nav; cards omit category badge | **Y** | Implementation deferred to BPE-01/02+ |

**Fast path:** not applicable (scenario + journey + IA drift).

---

## Proposed target state

### UX (match Experts)

- Below the Playbooks page header, render:
  ```html
  <nav class="nav nav-pills flex-wrap justify-content-center mb-3 experts-category-pills"
       aria-label="Playbook category" data-testid="playbooks-category-tabs">
  ```
  Reuse the existing `experts-category-pills` styles so the control is visually identical.
- First pill: **All categories** (`?category=all` or omit / default).
- Then Product, Development, Research, Design, Data Science, Creative, Business, Investment, Management, Other — same order as `Playbook.CATEGORY_CHOICES`.
- Stable hooks: `playbooks-category-all`, `playbooks-category-{slug}`, active pill `aria-current="page"`.
- Choosing a pill **immediately** filters the card grid (owned + public-by-others + team, or guest released-public set). Invalid `category` falls back to All (same as Experts).
- Empty selection: Experts-style info alert — e.g. `No playbooks in {Category} yet` with `data-testid="playbooks-category-empty"`.
- Default: All categories.

### Behavior

- Filter key is the playbook’s **stored** `category` slug (not author primary Experts category).
- Does **not** replace status/source filters from older LIST+FIND scenarios; those remain deferred/out of MVP card-grid as-built unless separately requested.
- Guest browse gets the same pills over the guest-visible set only.

### Spec diffs to apply after approval (in-place)

1. **User journey** — FOB-PLAYBOOKS-LIST+FIND-1: document the Experts-identical category pill row and empty-category state for auth + guest.
2. **Feature file** — revise LIST+FIND-07 from select/badge to pill navigation; add guest scenario or extend guest-browse.
3. **IA guidelines** — one sentence under playbook book-card grid: category filter uses Experts compact pills, not `form-select-sm`.
4. **Dialogue map** — annotate FOB-PLAYBOOKS-LIST+FIND-1 with category pills / `?category=`.

### Out of scope for this change request

- Implementing code/tests (BPE-01 → BPE-02+ after GO).
- Search box, status/source filters, table layout.
- Changing Experts.

---

## Open questions (approval gate)

1. **Visibility after release (ops, parallel ask):** When releasing current drafts, keep existing visibility, or set all to **public** so guests see them?
2. **Test drafts:** Release UAT / arch / “My Journey” drafts too, or only content playbooks (VPD, Katalist, Business Idea, GUI for UX)?
3. **Card badge:** Should each playbook card also show the category label (detail already does), or pills-only?

---

## Approval checklist

- [ ] Target UX: Experts-identical category pills on Playbooks list (auth + guest)
- [ ] Spec layers above approved for in-place edit
- [ ] Open questions answered
- [ ] No product code in BPE-08

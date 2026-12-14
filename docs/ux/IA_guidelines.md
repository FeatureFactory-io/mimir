# Mimir Information Architecture Guidelines

> Shared with Huginn (`../huginn/docs/ux/IA_guidelines.md`) — same `--hg-*` tokens and `.hg-*` component classes in `static/css/design-system.css`.
> Companion to `docs/features/user_journey.md`. Last updated: July 2026 — unified with Huginn design system.

> Act 18 replay extension: Experts inherits this design system. Its specific
> recipe and responsive coverage contract are documented below; mockups must
> render the actual shared assets, not reproduce them in a separate visual theme.

---

## Philosophy

Bootstrap-first. Use Bootstrap 5.3.8 utilities, components, and CSS variables as the first choice.
Customize only when Bootstrap cannot express the requirement or when brand identity demands it.

Every component must be:
- **Testable** — `data-testid` on all interactive elements
- **Accessible** — semantic HTML, ARIA attributes, keyboard-navigable
- **Traceable** — screen identifiers flow through journey → diagram → feature file → template

---

## Table of Contents

1. [Technology Baseline](#1-technology-baseline)
2. [Design Tokens](#2-design-tokens)
3. [Skeleton & Layout](#3-skeleton--layout)
4. [Navigation](#4-navigation)
5. [Component Kit](#5-component-kit)
6. [Behavior & Interactions](#6-behavior--interactions)
7. [Icon System — Font Awesome Pro](#7-icon-system--font-awesome-pro)
8. [Charts — Apache ECharts](#8-charts--apache-echarts)
9. [Accessibility](#9-accessibility)
10. [Screen ID Convention](#10-screen-id-convention)

---

## 1. Technology Baseline

| Concern | Library | Version | Load |
|---|---|---|---|
| CSS framework | Bootstrap | 5.3.8 | CDN — `cdn.jsdelivr.net/npm/bootstrap@5.3.8` |
| Icons | Font Awesome Pro | 6.x | Kit — `kit.fontawesome.com` (Mimir production) |
| Charts | Apache ECharts | 5.5.x | CDN — `cdn.jsdelivr.net/npm/echarts@5.5.1` |
| Interactivity | HTMX | 2.0.x | CDN — `unpkg.com/htmx.org@2.0.4` |
| Typography | Montserrat | — | Google Fonts — `fonts.googleapis.com/css2?family=Montserrat:wght@400;500;600;700&display=swap` |

**FA note (Mimir):** Production uses Font Awesome Pro via Kit. Prefer `fa-solid` / `fa-regular` / `fa-brands`. Huginn mockups may reference Kit-only icons; keep nav icons aligned with `templates/base.html`.

**Bootstrap upgrade policy**: track 5.3.x patch releases; evaluate minor bumps (5.4+, 6.x) as an explicit ADR.

**CSS load order:** Bootstrap CDN → `static/css/design-system.css` (Huginn `hg-*` system) → `static/css/mimir-app.css` (Content Browser, playbook cards, chrome).

---

## 2. Design Tokens

All tokens are CSS custom properties on `:root`. Bootstrap's own vars are overridden where needed.

### 2.1 Brand Tokens

```css
:root {
  /* Primary — slate-blue "command" */
  --hg-primary:     #1f3a5f;
  --hg-primary-700: #16294a;   /* hover / active state */
  --hg-primary-100: #e7eef7;   /* tinted bg, callout panels */

  /* Accent — muted gold, used sparingly */
  --hg-accent:      #c9a227;
  --hg-accent-700:  #8e7012;

  /* Surface / ink */
  --hg-bg-body:     #f5f7fa;   /* page background */
  --hg-bg-surface:  #ffffff;   /* card / panel surface */
  --hg-ink:         #1a1f2e;   /* primary text */
  --hg-ink-muted:   #5a6478;   /* secondary text, labels */
  --hg-border:      #e3e7ee;   /* card borders, dividers */

  /* Bootstrap overrides */
  --bs-primary:          var(--hg-primary);
  --bs-primary-rgb:      31, 58, 95;
  --bs-body-bg:          var(--hg-bg-body);
  --bs-body-color:       var(--hg-ink);
  --bs-border-color:     var(--hg-border);
  --bs-link-color:       var(--hg-primary);
  --bs-link-hover-color: var(--hg-primary-700);
}
```

### 2.2 RYG Semantic Tokens (locked)

Status colours are fixed — they drive the Tactical Plot health system and must not be repurposed for decoration.

```css
:root {
  --hg-red:    #dc3545;   /* = Bootstrap --bs-danger   */
  --hg-orange: #fd7e14;   /* = Bootstrap --bs-orange   */
  --hg-yellow: #ffc107;   /* = Bootstrap --bs-warning  */
  --hg-green:  #198754;   /* = Bootstrap --bs-success  */
  --hg-blue:   #0dcaf0;   /* = Bootstrap --bs-info     — Scheduled state */
  --hg-grey:   #6c757d;   /* = Bootstrap --bs-secondary — Expired/Revoked/Rejected */
}
```

**RYG usage rules**:

| Colour | Meaning | Examples |
|---|---|---|
| Red | Critical breach / token expired / error | Project card, data connection error |
| Orange | Warning breach / token expiring / degraded | Project card, expiry warning |
| Yellow | Minor breach | Project card |
| Green | OK / connected / accepted | Project card, sync status, Accepted badge |
| Blue | Scheduled / info | FRAGO scheduled state |
| Grey | Inactive / expired / rejected | FRAGO revoked, Decision rejected |

### 2.3 Spacing

Use Bootstrap's spacing utilities as-is (`m-0` through `m-5`, `p-0` through `p-5`). Component-specific spacing:

```css
:root {
  --hg-card-padding:   1.2rem 1.25rem;
  --hg-card-gap:       1rem;          /* row gap in card grid */
  --hg-section-gap:    2rem;          /* vertical gap between page sections */
  --hg-rail-padding:   0.85rem 1rem;
}
```

### 2.4 Typography

**Default typeface: Montserrat** (Google Fonts). Load all four weights used: 400 (body), 500 (medium emphasis), 600 (semi-bold headings), 700 (bold).

```html
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Montserrat:wght@400;500;600;700&display=swap" rel="stylesheet">
```

Override Bootstrap's font stack in the `:root` block:

```css
:root {
  --bs-font-sans-serif: 'Montserrat', system-ui, -apple-system, sans-serif;
  --bs-body-font-family: var(--bs-font-sans-serif);
}
```

Size scale and Huginn-specific classes:

```css
/* Sizes (Bootstrap defaults, documented here for reference) */
--bs-body-font-size: 1rem;      /* 16px */
--bs-h1-font-size:   2.5rem;
--bs-h2-font-size:   2rem;
--bs-h3-font-size:   1.75rem;

/* Huginn-specific overrides */
.hg-page-title  { font-size: 1.75rem; font-weight: 600; }
.hg-card-name   { font-size: 1rem;    font-weight: 600; }
.hg-label-caps  { font-size: 0.68rem; text-transform: uppercase; letter-spacing: 0.06em; }
```

**Weight conventions**:

| Weight | Token | Usage |
|---|---|---|
| 400 | regular | Body copy, table cells, descriptions |
| 500 | medium | Nav items, badge labels, secondary actions |
| 600 | semibold | Page titles, card names, column headers |
| 700 | bold | Primary CTA buttons, critical status labels |

### 2.5 Brand Assets

**Wordmark / logotype**: "Huginn" set in Montserrat 700, colour `--hg-primary` (`#1f3a5f`). Used in the navbar and on the login page.

**Logo mark** (the raven):

![Huginn raven logo mark](../../static/img/Huginn.jpeg)

*File*: `static/img/Huginn.jpeg` — monochrome geometric raven, black on white.

**Usage rules**:
- Navbar: logo mark at 32 × 32 px beside the "Huginn" wordmark.
- Login page: logo mark at 64 × 64 px above the wordmark.
- Do not recolour, stretch, or place on a busy background.
- Minimum clear-space: half the logo mark's height on every side.

---

## 3. Skeleton & Layout

### 3.1 Page Shell

Every page follows this structure (FOB-REALM-NAV-SIDEBAR):

```
<nav .hg-navbar data-testid="realm-navbar">
  FeatureFactory · Mimir (active) · Huginn · Yggdrasil · Heimdall
  … search · notifications · user | Register+Login
</nav>
<div .mm-app-shell>
  <aside data-testid="app-sidebar">   ← in-app primary nav (§4.2)
  <div>
    <div .hg-page-header>
    <main .hg-main>
  </div>
</div>
```

The realm bar is the dark `hg-navbar`. The app sidebar is a light left column (Webpixels pattern). Entity VIEW **context rails** (`col-md-4`) are separate from this sidebar.

### 3.2 Layout Patterns

| Pattern | Used by | Bootstrap classes |
|---|---|---|
| **3-column card grid** | Tactical Plot | `row g-3` / `col-md-6 col-xl-4` |
| **9+3 split** (cards + rail) | Tactical Plot | `col-lg-9` / `col-lg-3` |
| **Detail tabs card** | RoE VIEW, SitAwareness VIEW | `hg-detail-tabs-card` + `nav-tabs` |
| **2-pane chat** (conversation + context) | Gjallarhorn Chat | custom flex, fixed height |
| **Single-column form** | Create / Edit screens | `col-md-8 col-lg-6`, centred |
| **Full-width table** | LIST+FIND screens | Card shell + `table-responsive` + `table-hover` (§5.2 LIST+FIND data table) |
| **Filter row → table** | LIST+FIND screens | Filter controls in a `row` directly above the table card (§5.2) |
| **8+4 read + context rail** | Entity VIEW screens (§3.7) | `col-md-8` content / `col-md-4` rail |
| **Collection VIEW dashboard** | Collection VIEW screens (§3.7.1) | Full-width or dashboard-style; collection UI is primary |

### 3.3 Navbar CSS

```css
.hg-navbar {
  background: var(--hg-primary);
  border-bottom: 3px solid var(--hg-accent);
}
.hg-navbar .navbar-brand { color: #fff; font-weight: 600; }
.hg-navbar .navbar-brand .accent { color: var(--hg-accent); }
.hg-navbar .nav-link {
  color: rgba(255,255,255,0.82);
  padding: 0.5rem 0.9rem;
  border-radius: 4px;
  transition: background 0.12s;
}
.hg-navbar .nav-link:hover  { color: #fff; background: rgba(255,255,255,0.07); }
.hg-navbar .nav-link.active { color: #fff; background: rgba(255,255,255,0.13); }
```

### 3.4 Detail page header — primary actions (toolbar placement)

On **VIEW**, **LIST+FIND** (when a single primary CTA sits beside the title), and analogous screens, the row inside **`hg-page-header`** is a flex header:

| Rule | Detail |
|---|---|
| **Horizontal** | Title and meta on the **left**; action buttons grouped on the **right** (`justify-content-between`). |
| **Vertical** | The title block and the button group share **vertical center alignment** (`align-items-center` on the header row). Do **not** top-align the toolbar (`align-items-start`) unless there is an explicit layout exception. |
| **Toolbar semantics** | Wrap actions in `role="toolbar"` with a specific `aria-label` (e.g. `"Project actions"`, `"RoE actions"`). |
| **Responsive** | Use `flex-wrap` + `gap-3` so the toolbar wraps under the title on narrow viewports while preserving reading order. |

**Canonical reference (production):** `ui/templates/ui/projects/detail.html` — Project VIEW header.

Apply the same pattern to mockups and new surfaces (e.g. RoE VIEW, RoE list header with **New Rules of Engagement**) so detail-adjacent headers stay visually consistent with Projects.

### 3.5 List page headers — entity icon (default)

**LIST** and **LIST+FIND** screens (and the Tactical Plot index) use a single **page title row** that identifies the surface at a glance:

| Rule | Detail |
|---|---|
| **Icon + title** | The `<h1 class="hg-page-title">` is a flex row: leading Font Awesome icon + title text. Icon classes include **`hg-page-title-icon text-primary`** and **`aria-hidden="true"`** (decorative). Title words stay in a `<span>` when the `<h1>` is also `d-flex`. |
| **Nav alignment** | Prefer the **same icon** as the primary navbar entry for that surface (e.g. Plot → `fa-sharp fa-solid fa-wave-pulse`, SA → `fa-map-location-dot`, FRAGOs → `fa-puzzle`, RoE → `fa-ballot-check`, Projects → `fa-folder-open`, Data Sources → `fa-plug`). |
| **No count pill on the title row** | Do **not** place **`badge rounded-pill`** (or similar) beside the `<h1>` for row counts. Counts belong in the **subtitle** line below (`<p class="text-muted small">`), optionally wrapped in a `<span data-testid="…-count-badge">` for tests. |
| **Subtitle** | One muted line under the title: sync/meta text, count + short description, or both (e.g. `3 projects · Imported from…`). |

**References:** `ui/templates/ui/dashboard/projects.html` (Tactical Plot), `ui/templates/ui/projects/list.html` (LIST+FIND with toolbar).

### 3.6 Bulk actions bar (LIST with row selection)

Screens that combine **filters → table** with **checkbox-driven bulk operations** (e.g. FRAGO list: Revoke / Deactivate / Activate selected):

| Rule | Detail |
|---|---|
| **Placement** | Render the bulk bar **between** the filter row and the **table card** — same horizontal rhythm as the table (full content width). |
| **Alignment** | The bulk row is a flex container with **`justify-content-end`**: the label **Bulk actions:** and its buttons form a single cluster aligned to the **`inline-end`** (right in LTR). Use `flex-wrap` + `gap-2` so controls wrap cleanly on narrow viewports without overlapping the table. |
| **Button order (FRAGO bulk)** | After **Bulk actions:**, left → right (reading order): **Revoke** (destructive, outline-danger) → **Deactivate** (outline-secondary) → **Activate** (outline-success). |
| **Semantics** | Keep **`data-testid="…-bulk-bar"`** on the wrapper for integration tests; buttons remain outline variants (success / secondary / danger) per action severity. |

**Canonical reference:** `ui/templates/ui/fragos/list.html` (`fragos-bulk-bar`).

### 3.7 Entity VIEW — read column + context rail (8+4)

Every **entity VIEW** screen (Activity, Skill, Agent, Rule, Artifact, PIP, Team) dedicates roughly **⅔ of the content width to the primary body** and **⅓ to a context rail** on the right. You open the page to **read content**; everything else — metadata, relationships, "used in" lists — lives in the rail so you can glance at context **while** you read without it competing for horizontal space with the body.

**Not entity VIEW:** Playbook, Phase, and Workflow are **collections** — their VIEW pages exist to browse contained entities (Activities Flow, activity tables, Quick Stats, nested workflow lists). Those screens use **§3.7.1 Collection VIEW** instead of the 8+4 split.

#### Layout

```
<hg-page-header>                    ← full width: title, at-a-glance badges, toolbar (§3.4)
<div class="row">
  <div class="col-md-8">            ← primary read column (~⅔)
    [content card only]
  </div>
  <div class="col-md-4">            ← context rail (~⅓)
    [Details / Metadata]
    [Used in / Producer / Consumers / …]
    [related-entity summary cards]
  </div>
</div>
```

| Zone | Bootstrap | Purpose |
|---|---|---|
| **Primary read column** | `col-md-8` | **Content only** — the Markdown body you came to read (guidance, skill content, rule body, artifact description, PIP narrative, agent description, …). One focused card; no relationship lists, no metadata blocks. |
| **Context rail** | `col-md-4` | **Everything supplementary:** scalar metadata (`<dl>`, dates, type, status badges), parent context (Workflow, Playbook), M2M links (skills, rules, agent), **and relationship / usage lists** (input / output artifacts, producer / consumer activities, "used in activities", template download). Stack as compact cards; long lists scroll inside the card. |
| **Page header** | full width above split | Identity + actions only; repeat only the most important at-a-glance badges (ref label, order, status). Deeper fields belong in the rail **Details** card. |

**Responsive:** Below the `md` breakpoint the columns stack — content first, rail second — so reading order stays correct on mobile.

#### What goes where (decision rules)

| Put in **primary column** | Put in **context rail** |
|---|---|
| Rendered Markdown body (the entity's main text) | Scalar metadata (order, phase, type, required, dates) |
| Empty-state copy when there is no body yet | **Used in** / **Producer** / **Consumer** / dependency lists |
| | Parent context cards (Workflow, Playbook) with short teaser + **View** link |
| | M2M summaries (skills, rules, agent assignment) |
| | Downloadable assets (template file) as a compact card with action button |
| | Edit / assign shortcuts scoped to a related facet |

**Rule of thumb:** if it is not the sentence-level content the user came to read, it belongs in the rail — including long lists (e.g. 12 consumer activities). The rail is reference while reading, not a second content column.

#### Canonical reference

| Entity | Template | Read column | Context rail |
|---|---|---|---|
| **Activity** | `templates/activities/detail.html` | **Guidance** (Markdown + Mermaid) | Details, Workflow, Assigned Agent, Required Skills, Rules, Input / Output Artifacts |

**Activity VIEW** is the structural reference — all production **entity** VIEW templates listed below follow the same pattern.

Tabbed VIEW screens (e.g. Playbook tabs) apply **§3.7.1** on collection tabs and **§3.7** only where a tab shows a single entity's readable body.

#### 3.7.1 Collection VIEW — dashboard layout (Playbook, Phase, Workflow)

**Collection** VIEW pages group other entities. The **primary content is the collection itself** — not a Markdown body with metadata in a side rail.

| Collection | Primary content (main column / full width) | Secondary (optional rail or below) |
|---|---|---|
| **Playbook** | Description (full width); Overview tab: Quick Stats + Workflows preview (`col-md-8`) | "How to use Playbooks?" informer (§5.2 Informer callout), then Metadata card (`col-md-4`), Overview tab only |
| **Workflow** | Description (optional card); **Activities Flow** diagram (full width) | — |
| **Phase** | Description card; **Activities in this Phase** tables (full width, grouped by workflow) | — |

**Rules:**

- Do **not** force §3.7 8+4 on collections — e.g. do not put Activities Flow or phase activity tables in a `col-md-4` rail.
- Optional short description may appear above the collection UI; it is not the page's reason for being.
- Nested **entity** rows inside a collection (e.g. activity rows on Phase detail) keep their own Copy Prompt / View actions per §3.7 entity conventions on those rows only.
- **Copy Prompt** is for **entities** only — not on Playbook or Phase VIEW headers or LIST rows. **Workflow** is the exception (BPE-08): Copy Prompt appears on the Workflow VIEW header and on Workflow rows in the Playbook Overview, because the "How to use Playbooks?" informer promises it.

#### Adoption audit — entity VIEW (July 2026)

Production VIEW templates under `templates/*/detail.html`. **Entity §3.7 compliant** = `col-md-8` / `col-md-4` with **content only** in the read column and all supplementary cards in the rail.

| Entity | Template | Status | Read column | Context rail |
|---|---|---|---|---|
| **Activity** | `activities/detail.html` | ✅ Entity §3.7 | Guidance | Details, Workflow, Agent, Skills, Rules, Input / Output Artifacts |
| **Artifact** | `artifacts/detail.html` | ✅ Entity §3.7 | Description | Metadata, Producer, Consumer Activities, Template File |
| **Skill** | `skills/detail.html` | ✅ Entity §3.7 | Content | Details, Playbook, Activities Using This Skill |
| **Agent** | `agents/detail.html` | ✅ Entity §3.7 | Description | Details, Playbook, Used in Activities |
| **Rule** | `rules/detail.html` | ✅ Entity §3.7 | Content | Details, Playbook, Activities |
| **PIP** | `pips/detail.html` | ✅ Entity §3.7 | Summary + Changes | Details, Target Playbook |
| **Team** | `teams/detail.html` | ✅ Entity §3.7 | About (description) | Details, member/playbook counts |

#### Adoption audit — collection VIEW (July 2026)

| Collection | Template | Status | Primary content |
|---|---|---|---|
| **Playbook** | `playbooks/detail.html` | ✅ Collection §3.7.1 | Dashboard Overview: full-width description; col-8 Quick Stats + Workflows; col-4 Metadata |
| **Workflow** | `workflows/detail.html` | ✅ Collection §3.7.1 | Full-width Activities Flow; optional description card |
| **Phase** | `phases/detail.html` | ✅ Collection §3.7.1 | Full-width description + activities-by-workflow tables |

**Out of scope for §3.7 / §3.7.1:** embed fragments (`templates/*/_embed.html` — content-browser panes), mockups (`templates/mockups/**`), PIP Preview / Admin Review (derivative flows).

Shared rail utilities: `.mm-view-rail-scroll` / `.mm-view-rail-scroll-x` in `static/css/mimir-app.css` for long lists and wide graphs in the rail.

## 4. Navigation

### 4.1 Realm Nav

Persistent top bar (`data-testid="realm-navbar"`, `.hg-navbar`). Product switcher only — not methodology entities.

| Item | URL | Notes |
|---|---|---|
| FeatureFactory | `https://featurefactory.io` | Same tab |
| Mimir | this origin | `active` / `aria-current="page"` on FOB |
| Huginn | `https://huginn.featurefactory.io` | Same tab |
| Yggdrasil | `https://yggdrasil.featurefactory.io` | Same tab |
| Heimdall | `https://heimdall.featurefactory.io` | Same tab |

**Marks:** each item shows its file from `static/images/realm/` inside a **white circle** (featurefactory.io product-mark convention: white disc, `border-radius: 50%`, mark contained with a hair of padding). Files: `featurefactory-logo.png`, `mimir-logo.png`, `huginn-logo.jpeg`, `yggdrasil-logo.png`, `heimdall-logo.png`. Class: `.mm-realm-mark`.

**Right side (authenticated):** global search, notifications bell, user menu (View Profile, Logout).

**Right side (anonymous):** Register + Login only. No search, bell, or user menu.

### 4.2 App Sidebar (primary in-app nav)

Left column (`data-testid="app-sidebar"`). Mimir mark in the header. Sections:

| Section | Items (`data-testid`) |
|---|---|
| Workspace | Home — `nav-dashboard` → `/dashboard/` |
| Methodology | Playbooks `nav-playbooks`, Workflows `nav-workflows`, Phases `nav-phases`, Activities `nav-activities`, Artifacts `nav-artifacts`, Agents `nav-agents`, Skills `nav-skills`, Rules `nav-rules` |
| Collaborate | Teams `nav-teams`, PIPs `nav-pips` |

Icons match the former top-nav set (`fa-gauge`, `fa-book-sparkles`, …). Active item is the URL (`nav_section` / `aria-current="page"`), never a stored preference.

**Collapse (desktop `lg+`):** circular seam button (`data-testid="sidebar-collapse-toggle"`, `‹` expanded / `›` collapsed) slides the sidebar to width 0 — the same control as Content Browser’s left panel and Yggdrasil’s navigator. Persist only that boolean in `localStorage` key `mm-sidebar-collapsed` (`"1"` = collapsed). Restore on the next visit.

**Narrow (`< lg`):** offcanvas drawer; realm-bar control `data-testid="sidebar-toggler"`.

**Content Browser** is **not** in the realm bar or the sidebar. Open it from **Playbook VIEW** via the Content Browser button (`data-testid="playbook-content-browser"`) → `/browser/<playbook_pk>/`. Sidebar highlight for browser URLs maps to **Playbooks**.

**Anonymous sessions:** same realm bar + full sidebar (Teams and PIPs included). Auth-only targets (Home `/dashboard/`, Teams, PIPs) redirect to login. Methodology browse targets serve guest-readable content where implemented.

**Guest banner** (`data-testid="guest-auth-banner"`) on list and browse surfaces prompts sign-in to create or edit.

### 4.3 Breadcrumbs

Used on detail screens (VIEW, EDIT, CREATE nested under a parent entity):

```html
<nav aria-label="breadcrumb">
  <ol class="breadcrumb">
    <li class="breadcrumb-item"><a href="/playbooks/">Playbooks</a></li>
    <li class="breadcrumb-item active" aria-current="page">{{ playbook.name }}</li>
  </ol>
</nav>
```

### 4.4 Active State

Set `aria-current="page"` on the active **app sidebar** link and add `.active` class. Active section is computed by `primary_nav_section` in `methodology/context_processors.py`. Realm item **Mimir** stays active for the whole FOB. Collapse state is not part of the active item.

### 4.5 Mimir-specific surfaces

| Surface | Pattern | CSS / template |
|---|---|---|
| **Playbook book-card grid** | LIST uses book-style cards (not LIST+FIND table) | `.playbook-book-*` in `static/css/mimir-app.css`; `templates/playbooks/_playbook_list_card.html` |
| **Content Browser** | Full-viewport canvas; playbook-scoped URL only | `body.mm-content-browser`, `.mm-browser-*` in `mimir-app.css`; `templates/browser/browser_graph.html` |
| **PIP status badges** | Reviewed = purple | `.pip-status-reviewed` in `mimir-app.css` |
| **Playbook create wizard** | Multi-step forms with primary card headers | `templates/playbooks/create_wizard_*.html` |
| **Marketing landing** | Full-viewport hero + MCP connect section | `body.hg-landing`, `.hg-landing-*` in `design-system.css`; `templates/methodology/index.html` |

Huginn-only domains (Tactical Plot, FRAGO, RoE, SitRep) live in the Huginn repo — do not duplicate here.

---

## 5. Component Kit

### 5.1 Atoms

#### Buttons

**Icon requirement:** Every **action control** styled as a Bootstrap button (`<button class="btn …">` or `<a class="btn …">`) includes a **leading Font Awesome icon** (`fa-solid` / `fa-regular` / `fa-brands` as appropriate) with `me-1` spacing before the label, **`aria-hidden="true"`** on decorative icons. **Icon-only** buttons use a single icon plus mandatory `aria-label` / `title` (they do not duplicate label text). Plain text links (`<a>` without `.btn`) do not require icons.

All such buttons should also carry a Bootstrap **`tooltip`** (`data-bs-toggle="tooltip"`) where it adds clarity (required actions, destructive confirmations, toolbar overflow).

```html
<!-- Primary action -->
<button class="btn btn-primary" data-bs-toggle="tooltip" title="Import projects from a connected source"
        data-testid="import-projects-btn">
  <i class="fa-solid fa-plus me-1"></i> Import Projects
</button>

<!-- Secondary / outline -->
<button class="btn btn-outline-secondary btn-sm" data-bs-toggle="tooltip" title="Refresh now"
        data-testid="refresh-btn">
  <i class="fa-solid fa-arrows-rotate me-1"></i> Refresh
</button>

<!-- Danger -->
<button class="btn btn-danger" data-bs-toggle="tooltip" title="Disconnect this data source"
        data-testid="disconnect-btn">
  <i class="fa-solid fa-plug-circle-xmark me-1"></i> Disconnect
</button>

<!-- Warning (Archive / Revoke) -->
<button class="btn btn-warning" data-testid="archive-btn">
  <i class="fa-solid fa-box-archive me-1"></i> Archive
</button>
```

Bootstrap btn overrides to apply brand primary:

```css
.btn-primary {
  --bs-btn-bg:              var(--hg-primary);
  --bs-btn-border-color:    var(--hg-primary);
  --bs-btn-hover-bg:        var(--hg-primary-700);
  --bs-btn-hover-border-color: var(--hg-primary-700);
  --bs-btn-active-bg:       var(--hg-primary-700);
}
.btn-outline-primary {
  --bs-btn-color:           var(--hg-primary);
  --bs-btn-border-color:    var(--hg-primary);
  --bs-btn-hover-bg:        var(--hg-primary);
  --bs-btn-hover-border-color: var(--hg-primary);
}
```

#### Status Badges

```html
<!-- RYG status -->
<span class="badge" style="background: var(--hg-green)">Green</span>
<span class="badge" style="background: var(--hg-red)">Red</span>

<!-- Entity state badges -->
<span class="badge bg-success">Connected</span>
<span class="badge bg-warning text-dark">Token expiring</span>
<span class="badge bg-danger">Token expired</span>
<span class="badge bg-info text-dark">Scheduled</span>
<span class="badge bg-secondary">Expired</span>
<span class="badge bg-primary">Proposed</span>
```

#### Person avatar (initials circle)

When a screen presents a **person as its subject**, the identity mark is an initials circle. The Experts card, the public expert profile (Experts → View profile), and My Profile use that circle together. A new person-subject surface uses the same circle. Do not show the circle on the card and a Font Awesome user glyph, or a bare name, on either profile.

The circle is not a photo and not a page-title icon (§3.5). Account metadata that only names someone (author line, team member, navbar username) stays text.

| Property | Value |
|---|---|
| Element | `span.expert-avatar.rounded-circle` via `templates/includes/person_avatar.html` |
| Size | `3rem` square (`--expert-avatar-size`) |
| Fill / letters | `background: var(--hg-primary-100)`; letters `color: var(--hg-primary)`, semibold |
| Accessible name | `role="img"` and `aria-label="{Display name} initials"` |
| Initials | `display_initials`: uppercase first letter of each of the first two name parts. One name yields one letter. A blank name is rejected. Fallback display name is first + last, then username. |

```html
{% include "includes/person_avatar.html" with name="Sofia Reed" initials="SR" test_id="expert-profile-initials" only %}
```

#### Form Inputs

```html
<div class="mb-3">
  <label for="name" class="form-label">Name <span class="text-danger">*</span></label>
  <input type="text" class="form-control" id="name" name="name"
         placeholder="e.g. company-gitlab" required
         data-testid="datasource-name-input">
  <div class="invalid-feedback">Name is required.</div>
</div>

<div class="mb-3">
  <label for="type" class="form-label">Type</label>
  <select class="form-select" id="type" name="type" data-testid="datasource-type-select">
    <option value="">— choose —</option>
    <option value="gitlab">GitLab</option>
    <option value="jira" disabled>Jira (coming soon)</option>
  </select>
</div>
```

### 5.2 Molecules

#### LIST+FIND filter row

Scoped lists (RoE, Data Sources, Projects, FRAGOs, Decisions, …) use a **single horizontal filter row** between the page header and the data table.

**Behavior (app-wide)**

| Rule | Detail |
|---|---|
| **Immediate application** | Changing a filter **reloads or narrows results right away**. Do **not** use an **Apply**, **Filter**, or **Submit** button for standard dropdown / preset filters. |
| **Implementation** | Full-page `GET` with query params, HTMX (`change` on `<select>`, debounced `input` on search fields), or client-side filtering for static mocks — the **UX contract** is the same: no separate apply step. |
| **Combined search** | When a text search sits beside dropdowns, it should also take effect as the user types (debounce ~300ms) or on Enter, **without** a dedicated Search button unless the journey explicitly calls for a heavy query. |
| **No Clear / Reset row actions** | Do **not** place **Clear**, **Clear filters**, **Clear project**, or **Reset** buttons in the filter row. Users return to the default view by choosing **All** / the first empty option / clearing typed search — same interaction model everywhere so the row never grows mystery chrome. |

**Look and feel**

| Element | Pattern |
|---|---|
| **Placement** | Directly under **`hg-page-header`**, **`mb-3`** gap, then the table **`card`**. |
| **Layout** | `row g-3` with one **`col-md-*`** per filter (equal-width columns when counts match; responsive wrap on small screens). |
| **Labels** | **`label.form-label.hg-label-caps.mb-1`** above each control — small uppercase labels with letter-spacing (§2.4). |
| **Dropdowns** | **`select.form-select.form-select-sm`** — Bootstrap chevron, compact height. On the global page background, give controls a **soft filled look** with **`bg-body-secondary`**, **`border-0`**, and **`rounded-2`** so they match the RoE LIST+FIND reference screenshot. |
| **No trailing actions** | The filter row ends with the last filter control — **no** Apply, **no** Clear/Reset, **no** extra navigation disguised as filters (those belong in the page toolbar or breadcrumbs if truly needed). |

**Markup sketch**

```html
<div class="row g-3 mb-3" role="search" aria-label="{Entity} filters">
  <div class="col-md-4">
    <label class="form-label hg-label-caps mb-1" for="{id}-author">Author</label>
    <select class="form-select form-select-sm bg-body-secondary border-0 rounded-2"
            id="{id}-author" data-testid="{entity}-filter-author">
      <option>All</option>
      <!-- … -->
    </select>
  </div>
  <!-- one column per filter -->
</div>
```

**Canonical reference (mockup):** `ui/templates/ui/mockups/roe/list.html`.

#### LIST+FIND data table (card + table)

Primary entity lists use one **visual system** so scanning columns and row actions feels the same app-wide. **Canonical mock:** RoE list (`ui/templates/ui/mockups/roe/list.html`). **Canonical production:** RoE list (`ui/templates/ui/roe/list.html`).

**Structure**

| Layer | Classes / markup |
|---|---|
| **Shell** | `<div class="card border-0 shadow-sm rounded-3">` |
| **Body** | `<div class="card-body p-0">` — **always `p-0`** so the table is flush with the card edges; empty states use their own vertical padding (`py-5`) inside this same body. |
| **Scroll** | `<div class="table-responsive" data-testid="{entity}-table-wrap">` — wrapper **inside** `card-body`, never merged into one element with `table-responsive`. |
| **Table** | `<table class="table table-hover align-middle mb-0" data-testid="{entity}-table">` |
| **Header row** | `<thead class="table-light">` with `<th scope="col">` per column. |

**Rules**

| Rule | Detail |
|---|---|
| **Hover rows** | Use **`table-hover`**. Do **not** use **`table-striped`** on LIST+FIND entity lists — it fights the hover affordance and differs from the RoE reference. |
| **Density** | Default lists use **full** `.table` (not `table-sm`) unless the screen is explicitly a dense matrix (e.g. contributors grid) where product asks for compact rows; still keep the same card / `p-0` / `table-responsive` shell. |
| **Actions column** | Narrow `<th class="text-end ps-3" scope="col" style="width:3.25rem;">` with `<span class="visually-hidden">Row actions</span>` when the column holds kebab menus (§5.2 LIST+FIND Table — primary drill-down + kebab). |
| **Secondary tables** | Detail screens, sync logs, editor grids (`table-sm`, bordered variants) are **out of scope** for this pattern unless they are the main list for an entity. |

**Markup sketch**

```html
<div class="card border-0 shadow-sm rounded-3">
  <div class="card-body p-0">
    <div class="table-responsive" data-testid="{entity}-table-wrap">
      <table class="table table-hover align-middle mb-0" data-testid="{entity}-table">
        <thead class="table-light">
          <tr>
            <th scope="col">…</th>
            <th class="text-end ps-3" scope="col" style="width:3.25rem;">
              <span class="visually-hidden">Row actions</span>
            </th>
          </tr>
        </thead>
        <tbody>…</tbody>
      </table>
    </div>
  </div>
</div>
```

#### Project Card (Tactical Plot)

```html
<article class="hg-card" data-testid="project-card">
  <div class="color-bar {red|orange|yellow|green}"></div>
  <div class="card-body">
    <h3 class="hg-card-name">
      <i class="fa-brands fa-gitlab ds-icon"></i>
      {project-name}
      <!-- optional: -->
      <span class="hg-badge-frago ms-auto">FRAGO</span>
    </h3>
    <p class="hg-headline">{headline-from-sitrep}</p>
    <!-- SitRep micro-subcard (`.hg-sitrep-subcard*` in `static/css/huginn.css`): left accent, icon tile, linked headline (2-line clamp), meta row “Last SitRep · {time}”. See `ui/templates/ui/mockups/dashboard/projects.html`. -->
    <div class="hg-var-strip" aria-label="Master Variables">
      <span class="hg-var-dot {color}" title="Transparency"></span>
      <!-- × 7 -->
      <span class="hg-var-label">T·T·C·R·Q·X·N</span>
    </div>
  </div>
  <div class="card-foot">
    <span class="hg-sync {ok|warn|err}">
      <i class="fa-solid fa-circle-check"></i> synced {N} ago
    </span>
    <span>
      <i class="fa-solid fa-ballot-check"></i> {roe-name}
      <i class="fa-solid fa-arrows-rotate" title="Auto-tracking latest"></i>
      <!-- or: <i class="fa-solid fa-thumbtack" title="Pinned to v{N}"></i> -->
    </span>
  </div>
</article>
```

CSS:

```css
.hg-card {
  background: var(--hg-bg-surface);
  border: 1px solid var(--hg-border);
  border-radius: 8px;
  overflow: hidden;
  display: flex; flex-direction: column;
  transition: box-shadow 0.15s, transform 0.15s;
  cursor: pointer;
}
.hg-card:hover {
  box-shadow: 0 4px 14px rgba(31, 58, 95, 0.12);
  transform: translateY(-1px);
}
.color-bar        { height: 6px; }
.color-bar.red    { background: var(--hg-red); }
.color-bar.orange { background: var(--hg-orange); }
.color-bar.yellow { background: var(--hg-yellow); }
.color-bar.green  { background: var(--hg-green); }

.card-foot {
  padding: 0.6rem 1.2rem;
  border-top: 1px solid var(--hg-border);
  background: #fafbfd;
  font-size: 0.78rem;
  display: flex; justify-content: space-between; align-items: center;
}
```

#### LIST+FIND Table — primary drill-down + kebab menu

Do **not** use a permanent strip of icon-only buttons in the Actions column (hard to scan on mobile; visually noisy). Instead:

| Rule | Detail |
|---|---|
| **Primary VIEW** | The row’s **canonical entity label** (Name, Title, Headline, Jira key, …) is a **text link** to the VIEW/detail route. Use class **`hg-list-name-link`** (see `static/css/huginn.css`). |
| **Secondary actions** | Place Edit, Clone, Import, Archive, Disconnect, etc. in a **single kebab control** (`fa-ellipsis-vertical`) opening a **Bootstrap dropdown**. |
| **Actions column header** | Omit a visible **Actions** label; use a **narrow column** with `<span class="visually-hidden">Row actions</span>` so screen readers still get a header. |
| **Dropdown clipping** | Inside `.table-responsive`, set **`data-bs-popper-config='{"strategy":"fixed"}'`** on the dropdown toggle so menus are not clipped by overflow. |
| **Destructive actions** | Put **Disconnect / Delete / Revoke** after a **divider**, with **`text-danger`** on the menu item. |
| **`role="toolbar"`** | The kebab column is not a full toolbar (single control); the toggle uses **`aria-label="Actions for {entity}"`**. |

```html
<div class="table-responsive" data-testid="{entity}-table-wrap">
  <table class="table table-hover align-middle mb-0" data-testid="{entity}-table">
    <thead class="table-light">
      <tr>
        <th scope="col">{Col1}</th>
        <th scope="col">{Col2}</th>
        <th class="text-end ps-3" scope="col" style="width:3.25rem;">
          <span class="visually-hidden">Row actions</span>
        </th>
      </tr>
    </thead>
    <tbody>
      <tr data-testid="{entity}-row-{{ id }}">
        <td>{…}</td>
        <td>
          <a href="{detail-url}" class="hg-list-name-link fw-semibold d-inline-block"
             data-testid="{entity}-row-name-{{ id }}">{{ display_name }}</a>
        </td>
        <td class="text-end ps-3 align-middle">
          <div class="dropdown d-inline-block">
            <button type="button" class="btn btn-sm btn-outline-secondary border-0 px-2"
                    id="{entity}-row-menu-{{ id }}"
                    data-bs-toggle="dropdown"
                    data-bs-popper-config='{"strategy":"fixed"}'
                    aria-expanded="false" aria-haspopup="true"
                    aria-label="Actions for {{ display_name }}"
                    data-testid="{entity}-row-actions-{{ id }}">
              <i class="fa-solid fa-ellipsis-vertical" aria-hidden="true"></i>
            </button>
            <ul class="dropdown-menu dropdown-menu-end shadow-sm" aria-labelledby="{entity}-row-menu-{{ id }}">
              <li><a class="dropdown-item" href="{edit-url}" data-testid="{entity}-action-edit-{{ id }}">…</a></li>
              <li><hr class="dropdown-divider"></li>
              <li><a class="dropdown-item text-danger" href="{delete-url}" data-testid="{entity}-action-delete-{{ id }}">…</a></li>
            </ul>
          </div>
        </td>
      </tr>
    </tbody>
  </table>
</div>
```

**Exceptions:**

- **Dense authoring grids** (e.g. Variables / Tables rows inside CREATE/EDIT forms) may keep **inline duplicate/remove** icon pairs — that is not LIST+FIND.
- Choose whichever column is the stable human identifier per entity (RoE **Name**, FRAGO **Title**, SitRep **Headline**, …).

#### Detail VIEW — primary tabs (RoE, Project, …)

For entity VIEW screens with multiple large regions, use the **same card + tabs pattern** as Project detail (`ui/templates/ui/projects/detail.html`):

- Wrapper: **`card … hg-detail-tabs-card`**
- Tabs: **`ul.nav.nav-tabs.card-header-tabs`** with **`role="tablist"`**; each tab is an **`a.nav-link`** (full-page navigation via query string is fine for MVP).
- Panels: **`div.card-body`** with **`role="tabpanel"`** / **`aria-labelledby`** matching tab ids.

Example RoE VIEW: tabs **Rules of Engagement** (current snapshot: Metadata, Workflow, Variables, Tables, Used by) and **Versions** (immutable version log). Top toolbar stays **above** the tab card (Validate, Clone, Edit).

#### Informer callout

A short, dismissible "how to use this" panel at the top of a context rail. First user: **How to use Playbooks?** on Playbook VIEW → Overview (above Metadata).

- Shell: standard `card mm-how-to-use` (1px `--hg-border`, no accent stripe); header tinted `--hg-primary-100` with `--hg-primary` text (§2.1 "callout panels"). Where the informer mentions a button, show a greyed, `aria-hidden` specimen of the real one (e.g. the Copy Prompt toolbar button). Do **not** use Bootstrap info/blue (§2.2: blue is a locked state colour) and do not stack it visually with `alert-info` banners.
- Header: leading FA icon + `h5`; chevron toggle (`btn btn-link`, `aria-expanded`, `title`, `aria-label`) collapses the body (`collapse`).
- Remember the choice per browser: boolean in `localStorage` (`mm-how-to-use-collapsed`); no server state.
- Links are real routes with tooltips; no `href="#"`.
- Test ids: `playbook-how-to-use`, `playbook-how-to-use-toggle`, `playbook-how-to-use-{register,token,connect}`.
- Mockup: `/mockups/playbooks/how-to-use/`.

#### Empty State

```html
<div class="text-center py-5 text-muted" data-testid="{entity}-empty-state">
  <i class="fa-solid fa-{icon} fa-2x mb-3 d-block" style="color: var(--hg-border)"></i>
  <p class="mb-1 fw-medium">{No entities yet.}</p>
  <p class="small mb-3">{Explanatory sentence.}</p>
  <a href="{create-url}" class="btn btn-primary btn-sm" data-testid="empty-state-cta">
    <i class="fa-solid fa-plus me-1"></i> {CTA Label}
  </a>
</div>
```

#### Inline form action

A small settings form inside a card (e.g. Profile → *Your contributions*: **Show me on Experts**, **Share my email**) is not a Create/Edit page, so it has no page toolbar. Its action is a component of its own:

- Placement: a `d-flex justify-content-end` row **directly below the fields**, so the button sits at the **bottom-right** of the field block (`data-testid="<form>-actions"`).
- Visibility: the button is **hidden until a field differs from its rendered value** and hides again when the user restores it. Mark the form `data-dirty-gated` and the button `data-dirty-action hidden`; `static/js/dirty_gated_form.js` does the rest. No change, no Save.
- Look: `btn btn-primary btn-sm` with `fa-floppy-disk` (§5.1, §7.1) and a tooltip.

#### Summary list cards (Profile: My PIPs, My playbooks)

Compact record lists inside half-width cards must never scroll sideways or slide under a neighbour (§11 allows `.table-responsive` scrolling for dense data tables; these summary lists are not dense data).

- **Columns:** `col-12 col-xxl-6`. The two cards stack until `xxl`, so a table never gets squeezed into half of a laptop-width content area.
- **Two representations:** a table from `md` up (`table-responsive d-none d-md-block`, cells `text-break`) and a stacked `list-group` below `md` (`d-md-none`): title, muted secondary line, status badge and View action per row.
- Test ids: `profile-<entity>-section`, `-table-wrap`, `-list`.

#### Panel toggle

The circular chevron that collapses a side panel is one component, `mm-panel-toggle` (20px white circle, 1px `--hg-border`, soft shadow, `#344054` chevron `‹` / `›`). It is used by the **app sidebar** (`sidebar-collapse-toggle`, positioned by `mm-sidebar-panel-toggle`) and the **Content Browser left panel** (`browser-toggle-left-panel`, positioned by `mm-browser-panel-toggle`). New collapsible panels reuse it; do not restyle a Bootstrap button into a circle (the dark `btn-outline-secondary` ring is the bug this rule prevents). Parity is proved by `tests/e2e/test_panel_toggle_parity.py`, which also asserts each toggle is **displayed, hit-testable (`elementFromPoint`) and not clipped** — equal computed styles alone cannot see a `display:none` or an `overflow:hidden` parent. A collapsed panel's toggle centres **10px** from its container's left edge so the 20px circle is never half-hidden.

#### Side Rail

```html
<aside class="hg-rail" aria-label="{Rail title}">
  <h6 class="hg-label-caps">{Section title}</h6>
  <div class="hg-rail-item {err?}">
    <i class="fa-solid fa-{icon}"></i>
    <div>
      <div class="fw-medium">{Title}</div>
      <div class="text-muted small">{Detail}</div>
    </div>
  </div>
</aside>
```

```css
.hg-rail {
  background: var(--hg-bg-surface);
  border: 1px solid var(--hg-border);
  border-radius: 8px;
  padding: var(--hg-rail-padding);
}
.hg-rail-item {
  display: flex; gap: 0.5rem;
  padding: 0.4rem 0;
  font-size: 0.83rem;
  border-bottom: 1px dashed var(--hg-border);
}
.hg-rail-item:last-child { border-bottom: 0; }
.hg-rail-item i          { color: var(--hg-orange); margin-top: 0.12rem; flex-shrink: 0; }
.hg-rail-item.err i      { color: var(--hg-red); }
```

### 5.3 Organisms

#### Page Header

Use **`rounded-2`** on the header panel where the shell matches Projects / RoE (white bar inside `main`). Primary actions follow **§3.4** (right-aligned group, **vertically centered** with the title block).

```html
<section class="hg-page-header rounded-2 mb-3 d-flex flex-wrap align-items-center justify-content-between gap-3">
  <div class="flex-grow-1">
    <h1 class="hg-page-title mb-1">{Page Title}</h1>
    <p class="text-muted small mb-0">{subtitle · meta}</p>
  </div>
  <div class="d-flex flex-wrap gap-2 justify-content-end align-items-center flex-shrink-0"
       role="toolbar" aria-label="{Entity} actions">
    <!-- Outline / secondary actions first; primary CTA last when matching Project VIEW -->
    <button type="button" class="btn btn-outline-primary btn-sm">…</button>
    <a class="btn btn-outline-secondary btn-sm" href="#">…</a>
    <a class="btn btn-primary btn-sm" href="#">…</a>
  </div>
</section>
```

```css
.hg-page-header {
  background: var(--hg-bg-surface);
  border-bottom: 1px solid var(--hg-border);
  padding: 1rem 0;
}
```

#### Summary Strip (Tactical Plot)

```html
<div class="hg-summary-strip" role="status" aria-label="Project health summary">
  <span class="hg-pill"><span class="dot red"></span><strong>2</strong>&nbsp;red</span>
  <span class="hg-pill"><span class="dot orange"></span><strong>1</strong>&nbsp;orange</span>
  <span class="hg-pill"><span class="dot yellow"></span><strong>4</strong>&nbsp;yellow</span>
  <span class="hg-pill"><span class="dot green"></span><strong>6</strong>&nbsp;green</span>
</div>
```

```css
.hg-summary-strip { display: flex; gap: 0.65rem; flex-wrap: wrap; }
.hg-pill {
  display: inline-flex; align-items: center; gap: 0.45rem;
  padding: 0.35rem 0.8rem; border-radius: 999px;
  font-size: 0.8125rem; font-weight: 500;
  background: var(--hg-bg-surface);
  border: 1px solid var(--hg-border);
}
.hg-pill .dot { width: 0.5rem; height: 0.5rem; border-radius: 50%; }
.hg-pill .dot.red    { background: var(--hg-red); }
.hg-pill .dot.orange { background: var(--hg-orange); }
.hg-pill .dot.yellow { background: var(--hg-yellow); }
.hg-pill .dot.green  { background: var(--hg-green); }
```

---

## 6. Behavior & Interactions

### 6.1 HTMX Swap Patterns

| Trigger | `hx-target` | `hx-swap` | Notes |
|---|---|---|---|
| Filter / search form | `#table-container` | `innerHTML` | Debounced via `hx-trigger="input changed delay:300ms"`; `<select>` filters fire on **`change`** — **no Apply button** (§5.2 LIST+FIND filter row) |
| Inline form submit | `#form-container` | `outerHTML` | Replaces the whole form section on success |
| Detail panel open | `#detail-panel` | `innerHTML` | Right-rail detail in LIST+FIND screens |
| Toast (server push) | `#toast-container` | `beforeend` | Append new toast; JS auto-shows it |
| Page-level redirect | — | — | Django returns `HX-Redirect` header; HTMX follows it |

CSRF token injection (already in `base.html`):

```js
document.body.addEventListener("htmx:configRequest", (e) => {
  e.detail.headers["X-CSRFToken"] = "{{ csrf_token }}";
});
```

### 6.2 Toast Notifications

```html
<div id="toast-container" class="toast-container position-fixed bottom-0 end-0 p-3" aria-live="polite">
  <!-- Success -->
  <div class="toast align-items-center text-bg-success border-0 show" role="alert"
       data-bs-autohide="true" data-bs-delay="4000" data-testid="success-toast">
    <div class="d-flex">
      <div class="toast-body">
        <i class="fa-solid fa-circle-check me-2"></i> {Message}
      </div>
      <button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast"></button>
    </div>
  </div>

  <!-- Error -->
  <div class="toast align-items-center text-bg-danger border-0 show" role="alert"
       data-testid="error-toast">
    <div class="d-flex">
      <div class="toast-body">
        <i class="fa-solid fa-circle-exclamation me-2"></i> {Message}
      </div>
      <button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast"></button>
    </div>
  </div>
</div>
```

### 6.3 Confirmation Modals

Used for destructive actions (Delete, Disconnect, Archive, Revoke).

```html
<div class="modal fade" id="{action}Modal" tabindex="-1" aria-labelledby="{action}ModalLabel"
     data-testid="{action}-modal">
  <div class="modal-dialog">
    <div class="modal-content">
      <div class="modal-header">
        <h5 class="modal-title" id="{action}ModalLabel">{Confirm Action}?</h5>
        <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Close"></button>
      </div>
      <div class="modal-body">
        <p>{Consequence sentence. What happens next.}</p>
        <!-- Optional: secondary detail in muted text -->
        <p class="text-muted small">{e.g. "N project(s) will be orphaned."}</p>
      </div>
      <div class="modal-footer">
        <button type="button" class="btn btn-secondary" data-bs-dismiss="modal">Cancel</button>
        <button type="button" class="btn btn-{danger|warning}" data-testid="{action}-confirm-btn">
          <i class="fa-solid fa-{icon} me-1"></i> {Action Label}
        </button>
      </div>
    </div>
  </div>
</div>
```

### 6.4 Loading / Empty / Error States

Every list and data section must handle all three:

| State | Pattern |
|---|---|
| Loading | `<div class="spinner-border spinner-border-sm text-secondary" role="status">` inside the target container |
| Empty | `.hg-empty-state` component (§5.2) |
| Error | Inline `<div class="alert alert-danger" role="alert">` with error message and retry option |

---

## 7. Icon System — Font Awesome Pro

Mimir loads Font Awesome **Pro** via Kit (§1; `templates/base.html`). **`fa-solid` (filled) is the primary style.** `fa-regular` is allowed; `fa-brands` for logos. Pro-only glyphs (e.g. `fa-book-sparkles`, `fa-brain-circuit`) are in use and are fine.

### 7.1 Standard Icon Mapping

| Action / Concept | Icon class | Notes |
|---|---|---|
| Create / Add | `fa-plus` | |
| Edit | `fa-pen` | |
| View / Inspect | `fa-eye` | |
| Delete | `fa-trash` | |
| Archive | `fa-box-archive` | |
| Revoke | `fa-ban` | |
| Save | `fa-floppy-disk` | |
| Cancel | `fa-xmark` | |
| Search | `fa-magnifying-glass` | |
| Filter | `fa-filter` | |
| Refresh / Sync | `fa-arrows-rotate` | |
| Import | `fa-file-import` | |
| Tactical Plot | `fa-grip-vertical` | |
| Project | `fa-folder-open` | |
| RoE | `fa-ballot-check` | |
| Data Source | `fa-plug` | |
| FRAGO | `fa-flag` | |
| Decision | `fa-gavel` | |
| SitRep | `fa-display-chart-up-circle-currency` | |
| Variables | `fa-chart-line` | |
| Contributors | `fa-users` | |
| Action Stations | `fa-list-check` | |
| Chat / Gjallarhorn | `fa-comments` | |
| Situational Awareness | `fa-map-location-dot` | |
| Status: OK / Connected | `fa-circle-check` | green |
| Status: Warning | `fa-triangle-exclamation` | orange |
| Status: Error | `fa-circle-exclamation` | red |
| Status: Syncing | `fa-circle-half-stroke fa-spin` | |
| Auto-tracking | `fa-arrows-rotate` | small, muted |
| Pinned version | `fa-thumbtack` | small, muted |
| GitLab | `fa-brands fa-gitlab` | |
| GitHub | `fa-brands fa-github` | |
| Jira | `fa-brands fa-jira` | |
| User | `fa-circle-user` | |
| Crow (brand) | `fa-crow` | navbar brand only |

### 7.2 Icon Usage Rules

- **Buttons:** Normative rule — §5.1 Buttons (leading FA icon on every `.btn`, except icon-only controls).
- Icon-only buttons (table row actions) **must** have a `title` tooltip and `aria-label`.
- Use `me-1` margin between icon and label text.
- Never use icons for purely decorative purposes without `aria-hidden="true"`.

---

## 8. Charts — Apache ECharts

### 8.1 Data Pattern

Charts are data-driven. Django views return JSON; the template initialises the chart:

```python
# views/analytics.py
def variables_json(request, project_id):
    data = compute_throughput_series(project_id)
    return JsonResponse({"dates": data["dates"], "values": data["values"]})
```

```html
<!-- template -->
<div id="throughput-chart" style="height: 260px;" data-testid="throughput-chart"
     data-src="{% url 'variables-json' project.id %}"></div>

<script>
  const chart = echarts.init(document.getElementById("throughput-chart"));
  fetch(document.getElementById("throughput-chart").dataset.src)
    .then(r => r.json())
    .then(data => chart.setOption({ /* option */ }));
</script>
```

Tests assert on the JSON endpoint response — no browser rendering required.

### 8.2 Palette in Charts

Use token values in ECharts options:

```js
const HG = {
  primary: "#1f3a5f",
  red:     "#dc3545",
  orange:  "#fd7e14",
  yellow:  "#ffc107",
  green:   "#198754",
  muted:   "#5a6478",
  border:  "#e3e7ee",
};
```

Standard series colours (in order): `HG.primary`, `HG.green`, `HG.orange`, `HG.red`, `HG.yellow`.

### 8.3 Chart Conventions

- **Grid**: minimal — `left: "5%"`, `right: "3%"`, `containLabel: true`.
- **Tooltip**: `trigger: "axis"`, dark background (`backgroundColor: HG.primary`).
- **Legend**: top-right, small font.
- **X-axis**: date strings, `axisLabel.color: HG.muted`.
- **Y-axis**: no border, `splitLine.lineStyle.color: HG.border`.
- **Responsive**: call `chart.resize()` on window resize.

---

## 9. Accessibility

### 9.1 Semantic HTML

| Context | Element |
|---|---|
| Top navigation | `<nav aria-label="FeatureFactory realm navigation">` |
| App sidebar | `<aside aria-label="Mimir in-app navigation">` |
| Page main content | `<main>` |
| Side rail | `<aside aria-label="{rail title}">` |
| Article card | `<article>` |
| Data table | `<table>` with `<caption>` or `aria-label` |
| Status summary | `role="status"` or `aria-live="polite"` |

### 9.2 ARIA Requirements

- All icon-only buttons: `aria-label="{action}"`.
- All form inputs: `<label>` explicitly linked via `for`/`id`.
- Dynamic content updated via HTMX: wrap in `aria-live="polite"` region.
- Modal dialogs: `aria-labelledby` pointing to modal title; `tabindex="-1"` on `.modal`.
- Status badges that convey meaning via colour alone: add `aria-label` with text value.

### 9.3 Keyboard Navigation

- Tab order follows visual reading order.
- Modals trap focus while open (Bootstrap handles this).
- Dropdown menus navigable via arrow keys (Bootstrap handles this).
- Custom components (e.g. variable mini-strip) must have a text alternative (`aria-label` on the container).

### 9.4 Contrast

| Pair | Ratio target |
|---|---|
| Body text on surface | ≥ 4.5:1 (WCAG AA) |
| `--hg-ink` (#1a1f2e) on white | 16.6:1 ✓ |
| White on `--hg-primary` (#1f3a5f) | 8.2:1 ✓ |
| `--hg-ink-muted` (#5a6478) on white | 4.9:1 ✓ |
| Status badges (white text on status colour) | verify per badge; red/green/orange pass at ≥ 3:1 for large text |

---

## 10. Screen ID Convention

### 10.1 Format

```
{ENTITY}-{OPERATION}-{VERSION}
```

- `{ENTITY}` — uppercase entity name: `PLAYBOOKS`, `WORKFLOWS`, `ACTIVITIES`, `PHASES`, `ARTIFACTS`, `AGENTS`, `SKILLS`, `RULES`, `PIPS`, `TEAMS`, `BROWSER`, `AUTH`, `DASHBOARD`
- `{OPERATION}` — operation type (see §10.2)
- `{VERSION}` — integer, starts at `1`

**Mimir prefix:** Feature specs may use `FOB-` or act prefixes in feature files; screen IDs in templates follow `{ENTITY}-{OPERATION}-{VERSION}`.

### 10.2 Operations

Standard CRUDLF:

| Operation | Pattern | Example |
|---|---|---|
| `LIST+FIND` | List with search/filter — entry point | `PROJECTS-LIST+FIND-1` |
| `CREATE_{ENTITY}` | Creation form | `PLAYBOOKS-CREATE_PLAYBOOK-1` |
| `VIEW_{ENTITY}` | Read-only detail | `SITREP-VIEW_SITREP-1` |
| `EDIT_{ENTITY}` | Edit form | `FRAGOS-EDIT_FRAGO-1` |
| `DELETE_{ENTITY}` | Deletion confirmation | `PLAYBOOKS-DELETE_PLAYBOOK-1` |

Huginn extensions (established in `user_journey.md` §System Architecture Notes):

| Operation | Used by | Example |
|---|---|---|
| `IMPORT` | Projects | `PROJECTS-IMPORT-1` |
| `ARCHIVE_{ENTITY}` | Projects | `PROJECTS-ARCHIVE_PROJECT-1` |
| `REVOKE_{ENTITY}` | FRAGOs | `FRAGOS-REVOKE_FRAGO-1` |
| `VIEW` (no entity suffix) | SituationalAwareness, Variables | `VARIABLES-VIEW-1` |
| `EDIT` (no entity suffix) | SituationalAwareness | `SITAWARENESS-EDIT-1` |
| `CHAT` | Gjallarhorn | `CHAT-1` |

## 11. Experts replay recipe and responsive coverage contract

Experts extends the existing Bootstrap/Mimir shell and design tokens. It does
not add a second design system. Use Montserrat body text at 16px, existing page
title treatment (28px/600), `--hg-primary` slate blue and `--hg-accent` gold.
Use existing button, card, badge, breadcrumb and table classes. Add feature CSS
only for layout or controlled truncation; derive colors from existing variables.

| Screen ID | Recipe | Main content and controls |
| --- | --- | --- |
| FOB-EXPERTS-LIST+FIND-1 | Full-width ranked cards | Existing page header; category pills; five vertically ordered cards; initials circle beside each name; View profile and Reach out per card |
| FOB-EXPERT-VIEW-1 | 8+4 read and context rail (§3.7) | Same initials circle in the page header beside the name; full public contribution body first; **How they contribute** and **Where they contribute** in the rail; public released playbooks; contact toolbar |
| FOB-PROFILE-VIEW-1 | Existing account profile with contributions section | Same initials circle beside **My profile**; existing account functions retained; **How you contribute** and **Where you contribute**; four-line summary preview with accessible expansion; Show me on Experts and Share my email, both checked by default |
| FOB-EXPERTS-REACH-OUT-1 | Existing list/detail action cluster | Authenticated mailto; disabled guest button; disabled hidden-email button with no mailto |

### Exact display contract

- Title **Experts**, subtitle **Top contributors by playbook category**. Page
  title has no rank/count pill. Categories are Product, Development, Research,
  Design and Other. Use actual links with `aria-current`, preserving the query.
- Each ranked card has a readable rank, the initials circle (§5.1), display
  name, formatted total, primary playbook-category badge, hint and two named
  actions. The same circle sits in the public expert header and beside **My
  profile**. Those three surfaces use it together. The card body does not
  truncate the person's name or numeric value. Only the hint may use a two-line
  visual clamp; the full paragraph is available on View profile.
- Desktop places identity/hint before score/actions; narrow layouts stack the
  action cluster under the body. Rank order, reading order and keyboard order
  agree. Actions wrap without overlapping text or becoming unreachable.
- Public expert summary is always full text. Own-profile summary may collapse
  after four lines; Show more/Show less updates `aria-expanded` and
  `aria-controls`. Do not use cached summary prose for numeric totals.
- Guest Reach out has no email-bearing href. Its focusable wrapper exposes the
  exact text **You need to be logged in to reach out to the expert** through
  `aria-describedby`, pointer hover and keyboard focus. Keep Sign In/Register
  reachable. Never expose an account API token on a public expert screen.
- Own profile adds `profile-show-on-experts` and `profile-share-email` on the
  Karma card. Both default checked. Unchecking the first removes that person
  from every Experts list and makes `/experts/<username>/` a 404. Karma on the
  own profile continues. Unchecking the second keeps the card and profile, and
  disables Reach out for every visitor with the exact text **Expert chose not
  to share contact information.** That state has no `mailto` and no email
  address in the HTML, and it replaces the guest sign-in explanation.
- Empty Other uses **No experts in Other yet — release a playbook to be the
  first**. Empty evidence says **No public released playbooks to show**. The
  missing/non-expert route is 404, not a success-shaped empty profile.
- Stable hooks include `experts-leaderboard`, `experts-category-tabs`,
  `experts-card-<username>`, `expert-contribution-summary`, `expert-karma-total`,
  `profile-karma-card`, `profile-contribution-summary`, `profile-show-on-experts` and `profile-share-email`. Interactive controls
  receive their own stable `data-testid` and accessible names.

### Target CSS viewports

| Profile | Width | Height |
| --- | --- | --- |
| wide-low | 1280 | 800 |
| large-desktop | 1920 | 1080 |
| laptop | 1512 | 982 |
| tablet-portrait | 768 | 1024 |
| tablet-landscape | 1024 | 768 |
| phone | 390 | 844 |
| minimum-phone | 360 | 800 |

Render every registered Experts mockup at all seven profiles. Check the same
screen recipes: no page-level horizontal overflow, clipping or overlap; category
links wrap; detail body precedes rail below `md`; sidebar becomes the existing
offcanvas below `lg`; contact and profile actions remain reachable. At low
height, scroll the document normally rather than shrinking the text. Tables may
scroll inside `.table-responsive` only. No responsive exception is approved.

Record Screen ID, variant, recipe, viewport, result, screenshot, reviewer and
any defect in `docs/ux/experts-responsive-evidence.json`. Empty, guest, long text,
initials, missing summary and missing public evidence are actual design states,
not paragraphs standing in for unrendered screens. ESM-06 must inspect them.

Profiles display **How they contribute** and **Where they contribute** as two radar charts in the context rail. My profile uses **How you contribute** and **Where you contribute**. Both charts are the same include. The chart fills the card. Each spoke shows its name with its amount. The outer ring is the largest amount on that chart. Shorter spokes are drawn long enough to stay separate. The printed amounts are the ledger figures: Released playbooks, PIP contributions, Consumption, and Learning on the first chart; the category names and subtotals that already exist on the second. The experts list does not show these charts. Mike’s missing-summary state displays **2 released playbooks · 47 copies** on his public profile and leaderboard hint; the 47 GUI-copy events are a subset of his 470 total author-consumption awards.

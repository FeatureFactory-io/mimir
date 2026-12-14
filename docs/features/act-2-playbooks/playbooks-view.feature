Feature: FOB-PLAYBOOKS-VIEW_PLAYBOOK-1 View Playbook Details
  As a methodology author (Maria)
  I want to view complete playbook details
  So that I can understand the methodology structure and content

  # MVP simplified: Public playbooks — anyone including anonymous guests may view (read-only for non-owners).
  # Private playbooks — owner-only view, edit, and delete.
  # Edit and Delete actions are shown only to the owner regardless of visibility.
  # Export JSON, Release, Submit PIP, Duplicate — owner-only; guests never see these actions.

  Background:
    Given Maria is authenticated in FOB
    And the playbook "React Frontend Development" exists with:
      | field      | value                  |
      | author     | Mike Chen              |
      | version    | v1.2                   |
      | status     | Active                 |
      | source     | Downloaded (Usability) |
      | workflows  |                      3 |
      | activities |                     24 |
      | artifacts  |                     12 |

  Scenario: FOB-PLAYBOOKS-VIEW_PLAYBOOK-01 Open playbook detail page
    Given Maria is on FOB-PLAYBOOKS-LIST+FIND-1
    And "React Frontend Development" is in the list
    When she clicks [View] in the Actions menu
    Then she is redirected to FOB-PLAYBOOKS-VIEW_PLAYBOOK-1
    And she sees the playbook detail page
    And the breadcrumb shows "Playbooks > React Frontend Development > Overview"

  Scenario: FOB-PLAYBOOKS-VIEW_PLAYBOOK-02 View header information
    Given Maria is on the playbook detail page for "React Frontend Development"
    Then the header displays:
      | element       | value                        |
      | Name          | React Frontend Development   |
      | Version badge | v1.2                         |
      | Status badge  | Active (green)               |
      | Author        | Mike Chen (Usability family) |
      | Last modified |                  2 weeks ago |

  Scenario: FOB-PLAYBOOKS-VIEW_PLAYBOOK-03 View Overview tab content (default)
    Given Maria is on the playbook detail page
    Then the Overview tab is selected by default
    And she sees the full playbook description
    And she sees Quick Stats Card with:
      | stat       | count              |
      | Workflows  |                  3 |
      | Phases     |                  8 |
      | Activities |                 24 |
      | Artifacts  |                 12 |
      | Roles      |                  5 |
      | Skills     |                 24 |
      | Goals      | Coming soon (v2.1) |

  Scenario: FOB-PLAYBOOKS-VIEW_PLAYBOOK-04 View metadata in Overview
    Given Maria is on the Overview tab
    Then she sees Metadata section with:
      | field    | value                                   |
      | Category | Development                             |
      | Tags     | react, frontend, component-architecture |
      | Created  |                            3 months ago |
      | Source   | Downloaded from Usability family        |

  # Experts cross-link — public author only (listed + Karma > 0)
  Scenario: FOB-PLAYBOOKS-VIEW_PLAYBOOK-04f Metadata author links to public Experts profile
    Given a Public Released playbook authored by a listed Experts contributor with positive Karma
    When a viewer opens that playbook detail page
    Then the Metadata Author links to /experts/<username>/

  Scenario: FOB-PLAYBOOKS-VIEW_PLAYBOOK-04g Metadata author stays plain text when not public on Experts
    Given a playbook whose author is unlisted on Experts or has zero Karma
    When a viewer opens that playbook detail page
    Then the Metadata Author is plain text with no Experts profile link

  # MVP simplified: public playbooks are readable by any authenticated non-owner (Maria logged in).
  Scenario: FOB-PLAYBOOKS-VIEW_PLAYBOOK-04b Non-owner views Public playbook read-only
    Given Mike owns a Public Released playbook "React Frontend Development"
    And Maria is authenticated in FOB and is not the owner
    When Maria opens the playbook detail page for "React Frontend Development"
    Then she sees Visibility "Public" in the metadata header
    And she can read Overview, Workflows, and Activities tabs
    And [Edit] and [Delete] are not available to Maria (owner-only)
    And [Submit PIP] is not available to Maria (owner-only in MVP)
    And [Export JSON] is not available to Maria (owner-only)
    And she sees [Content Browser] linking to /browser/<pk>/ for that playbook
    # MVP: PIP submission is owner-only. Public viewers can view the playbook and its PIPs but cannot propose changes.

  # GUEST ACCESS — anonymous read-only public playbook view (@guest_access)
  Scenario: FOB-PLAYBOOKS-VIEW_PLAYBOOK-04d Guest views Public playbook read-only
    Given Bob is not logged in
    And Mike owns a Public Released playbook "React Frontend Development"
    When Bob opens the playbook detail page for "React Frontend Development"
    Then he sees Visibility "Public" in the metadata header
    And he can read Overview, Workflows, and Activities tabs
    And [Edit], [Delete], [Release], [Submit PIP], and [Export JSON] are not available
    And he sees [Content Browser] linking to /browser/<pk>/ for that playbook
    And he sees the guest banner with data-testid "guest-auth-banner"

  Scenario: FOB-PLAYBOOKS-VIEW_PLAYBOOK-04e Guest cannot view private playbook detail
    Given Bob is not logged in
    And Mike owns a Private Released playbook "Internal Security Playbook"
    When Bob GET "/playbooks/<private_pk>/"
    Then the response status is HTTP 404
    And Bob does not see playbook content

  Scenario: FOB-PLAYBOOKS-VIEW_PLAYBOOK-04c Content Browser entry on playbook detail
    Given Maria is on the playbook detail page for "React Frontend Development"
    Then she sees [Content Browser] in the header action bar immediately before [Back]
    And the button links to /browser/<pk>/ for that playbook
    And "Content Browser" is not shown in the top navigation bar

  # BPE-08 change: "How to use Playbooks?" informer — Overview tab, right rail, directly above Metadata.
  Scenario: FOB-PLAYBOOKS-VIEW_PLAYBOOK-09 Informer explains the two ways to use playbooks
    Given Maria is on the Overview tab
    Then data-testid "playbook-how-to-use" is rendered directly above data-testid "metadata-section"
    And its heading reads "How to use Playbooks?"
    And it explains: "Copy Prompt" on any Activity or Workflow, paste into your ADE prompt, no account needed
    And it explains: connect via MCP to read every playbook you have access to

  Scenario: FOB-PLAYBOOKS-VIEW_PLAYBOOK-09a Guest sees all three MCP steps
    Given Bob is not logged in
    When Bob opens the playbook detail page for a Public Released playbook
    Then the informer lists "Register", "API token" and "Connect your MCP" as steps 1-3
    And "Register" links to /auth/user/register/
    And "API token" links to /auth/user/profile/
    And "Connect your MCP" links to /#mcp-config
    And the informer is shown in addition to the guest banner "guest-auth-banner"

  Scenario: FOB-PLAYBOOKS-VIEW_PLAYBOOK-09b Signed-in user sees steps 2-3 only
    Given Maria is authenticated in FOB
    When she opens the playbook detail page
    Then the informer lists "API token" and "Connect your MCP" as steps 1-2
    And it does not show a "Register" step

  Scenario: FOB-PLAYBOOKS-VIEW_PLAYBOOK-09c Informer can be collapsed and the choice is remembered
    Given the informer is expanded
    When the viewer clicks data-testid "playbook-how-to-use-toggle"
    Then only the informer heading remains visible
    When the viewer opens another playbook detail page in the same browser
    Then the informer is collapsed
    # Only the boolean is stored client-side (localStorage key mm-how-to-use-collapsed); no server state.

  Scenario: FOB-PLAYBOOKS-VIEW_PLAYBOOK-09d Informer is Overview-only and read-only for all viewers
    Given any viewer who can read the playbook
    Then the informer appears on the Overview tab
    And it does not appear on the Workflows, History or Settings tabs
    And it does not depend on can_edit

  Scenario: FOB-PLAYBOOKS-VIEW_PLAYBOOK-05 View workflows list in Overview ✅ IMPLEMENTED
    Given Maria is on the Overview tab
    Then she sees Workflows Section
    And each workflow displays: Name, Description, Activity count
    And she sees [View Workflow] link for each workflow
    When she clicks [View Workflow] on "Component Design"
    Then she navigates to ACT 3: WORKFLOWS detail page
    # Implemented: Workflows shown with name, description, order badge
    # Clickable links to workflow detail pages
    # Quick edit button for each workflow

  Scenario: FOB-PLAYBOOKS-VIEW_PLAYBOOK-06 Navigate to Workflows tab ✅ IMPLEMENTED
    Given Maria is on the playbook detail page
    When she clicks the "Workflows" tab
    Then she sees the full list of workflows
    And workflows show dependency visualization (if any)
    And she sees workflow filtering options
    # Implemented: Workflows tab with embedded workflows list
    # Client-side filtering by name (search) and phase presence
    # Activity dependencies shown in individual workflow detail pages
    # 13 integration tests covering all aspects
    # Empty states for no workflows and filtered results

  Scenario: FOB-PLAYBOOKS-VIEW_PLAYBOOK-07 Add workflow button (editable playbooks only) ✅ IMPLEMENTED
    Given Maria owns the playbook "Product Discovery Framework"
    And she is on the Workflows tab
    Then she sees [Add Workflow] button
    When she is viewing a downloaded playbook "React Frontend Development"
    And she is on the Workflows tab
    Then the [Add Workflow] button is not visible
    When Bob is not logged in and views a Public Released playbook "React Frontend Development"
    And he is on the Workflows tab
    Then the [Add Workflow] button is not visible
    # Implemented: Add Workflow + Manage buttons in workflows section
    # Only visible if can_edit (owned playbooks)
    # Empty state with 'Create First Workflow' button

  Scenario: FOB-PLAYBOOKS-VIEW_PLAYBOOK-08 Navigate to History tab and see major + minor versions
    Given Maria is on the playbook detail page
    When she clicks the "History" tab
    Then she sees the version timeline in reverse-chronological order
    And versions are listed: v1.2, v1.1, v1.0 (most recent first)
    And each entry shows:
      | field          |
      | Version number |
      | Kind           |
      | Status         |
      | Date           |
      | Author         |
      | Description    |
      | Source         |
    And major entries (e.g., v1.0) are visually distinguished from minor entries (e.g., v1.1, v1.2)
      | kind  | indicator                                   |
      | major | highlighted card / badge "Release"          |
      | minor | compact row / badge "Minor"                 |
    And major entries display the release description provided at Release time
    And minor entries display the change summary
    And each version has [View This Version] and [Compare with Current] buttons

  Scenario: FOB-PLAYBOOKS-VIEW_PLAYBOOK-09 View specific version from History
    Given Maria is on the History tab
    When she clicks [View This Version] for v1.0
    Then she sees the playbook as it was in v1.0
    And a notice displays "You are viewing version v1.0 (not current)"
    And the notice includes the release description for v1.0
    And she sees [Return to Current Version] button

  Scenario: FOB-PLAYBOOKS-VIEW_PLAYBOOK-10 Compare versions
    Given Maria is on the History tab
    When she clicks [Compare with Current] for v1.0
    Then she sees the Version Comparison View
    And the view shows split-pane diff viewer
    And left pane shows "Version v1.0" with its release description
    And right pane shows "Current (v1.2)"
    And differences are highlighted:
      | color  | meaning  |
      | green  | Added    |
      | red    | Removed  |
      | yellow | Modified |

  Scenario: FOB-PLAYBOOKS-VIEW_PLAYBOOK-11 View PIP-sourced entries in History tab
    Given Maria is on the History tab
    And the playbook has minor versions sourced from PIPs:
      | Version | Source | PIP    | Description                              |
      |     1.1 | PIP    | PIP-12 | Add Activity "Generate Manifest"         |
      |     1.2 | PIP    | PIP-15 | 3 edits across Workflow BTE              |
    Then minor entries sourced from a PIP show a "PIP" badge
    And each PIP-sourced entry links to the originating PIP (PIP-12, PIP-15)
    And each linked PIP shows: Title, Submitter, Status, Related version

  Scenario: FOB-PLAYBOOKS-VIEW_PLAYBOOK-12 Navigate to Settings tab (owned playbooks only)
    Given Maria owns the playbook "Product Discovery Framework"
    And she is on the playbook detail page
    When she clicks the "Settings" tab
    Then she sees Settings tab content:
      | section             |
      | Visibility settings |
      | Publishing settings |
      | Sharing options     |
      | Transfer Ownership  |

  Scenario: FOB-PLAYBOOKS-VIEW_PLAYBOOK-13 Settings tab not visible for downloaded playbooks
    Given Maria is viewing downloaded playbook "React Frontend Development"
    Then the "Settings" tab is not visible
    And only tabs shown are: Overview, Workflows, History

  Scenario: FOB-PLAYBOOKS-VIEW_PLAYBOOK-14 Top actions for owned playbooks
    Given Maria owns the playbook "Product Discovery Framework"
    And she is on the playbook detail page
    Then she sees top action buttons:
      | button         |
      | Edit           |
      | Delete         |
      | Export JSON    |
      | Duplicate      |
      | Disable/Enable |
      | ...More        |

  Scenario: FOB-PLAYBOOKS-VIEW_PLAYBOOK-15 Top actions for downloaded playbooks
    Given Maria is viewing downloaded playbook "React Frontend Development"
    Then she sees limited action buttons:
      | button    |
      | Duplicate |
      | ...More   |
    And Edit, Delete, Export JSON buttons are not visible

  Scenario: FOB-PLAYBOOKS-VIEW_PLAYBOOK-16 Click Edit button ✅ IMPLEMENTED
    Given Maria owns the playbook
    And she is on the playbook detail page
    When she clicks [Edit]
    Then she is redirected to FOB-PLAYBOOKS-EDIT_PLAYBOOK-1
    And she sees the edit form pre-populated
    # Implemented: Edit button in header (if can_edit)
    # Full edit form with all fields pre-populated
    # Tests: 11 integration tests passing

  Scenario: FOB-PLAYBOOKS-VIEW_PLAYBOOK-17 Click Delete button
    Given Maria owns the playbook
    And she is on the playbook detail page
    When she clicks [Delete]
    Then the FOB-PLAYBOOKS-DELETE_PLAYBOOK-1 modal appears
    And she sees deletion confirmation

  Scenario: FOB-PLAYBOOKS-VIEW_PLAYBOOK-18 Export playbook to JSON ✅ IMPLEMENTED
    Given Maria owns the playbook "Product Discovery Framework"
    And she is on the playbook detail page
    When she clicks [Export JSON]
    Then a file download is triggered
    And the file is named "product-discovery-framework-v1.0.json"
    # Implemented: playbook_export view
    # JSON download with metadata
    # Filename format: name-vX.json
    # Owner-only: Bob (guest) and Maria viewing Mike's public playbook do not see [Export JSON]

  Scenario: FOB-PLAYBOOKS-VIEW_PLAYBOOK-19 Duplicate playbook ✅ IMPLEMENTED
    Given Maria is on the playbook detail page
    When she clicks [Duplicate]
    Then a modal appears "Duplicate playbook?"
    And she can enter a new name
    When she enters "React Frontend Development (My Copy)" and confirms
    Then a new local playbook is created
    And she is redirected to the new playbook's detail page
    # Implemented: playbook_duplicate view
    # Creates shallow copy (metadata only)
    # Sets source='owned', status='draft'

  Scenario: FOB-PLAYBOOKS-VIEW_PLAYBOOK-20 Disable/Enable toggle ✅ IMPLEMENTED
    Given Maria owns an Active playbook
    And she is on the playbook detail page
    When she clicks [Disable]
    Then a confirmation modal appears
    When she confirms
    Then the playbook status changes to "Disabled"
    And the status badge updates to gray
    And the button changes to [Enable]
    # Implemented: playbook_toggle_status view
    # Toggles active <-> disabled
    # Draft status stays draft

  Scenario: FOB-PLAYBOOKS-VIEW_PLAYBOOK-21 Back to playbooks list
    Given Maria is on the playbook detail page
    When she clicks [Back to Playbooks List] link
    Then she returns to FOB-PLAYBOOKS-LIST+FIND-1

  Scenario: FOB-PLAYBOOKS-VIEW_PLAYBOOK-22 Breadcrumb navigation
    Given Maria is on the playbook detail page
    And the breadcrumb shows "Playbooks > React Frontend Development > Overview"
    When she clicks "Playbooks" in the breadcrumb
    Then she returns to FOB-PLAYBOOKS-LIST+FIND-1

  Scenario: FOB-PLAYBOOKS-VIEW_PLAYBOOK-23 View playbook with optional Phases
    Given Maria is viewing a playbook with optional Phases
    Then the Quick Stats shows Phases count: 8
    When she is viewing a playbook without Phases
    Then the Quick Stats shows Phases: "N/A" or "0"

  Scenario: FOB-PLAYBOOKS-VIEW_PLAYBOOK-24 Status badge colors
    Given Maria views playbooks with different statuses
    Then she sees status badges with correct colors:
      | status   | color  |
      | Active   | green  |
      | Disabled | gray   |
      | Draft    | yellow |

  @completed
  Scenario: FOB-PLAYBOOKS-VIEW_PLAYBOOK-25 Quick Stats tiles are clickable drill-downs ✅ IMPLEMENTED
    Given Maria is on the playbook detail page for "React Frontend Development"
    And she sees the Quick Stats card with 7 tiles: Workflows, Phases, Activities, Artifacts, Agents, Skills, Rules
    Then each tile is rendered as an anchor with a visible hover affordance
    And each tile's link points to the playbook-scoped list URL for that entity
    And each link uses the playbook id of "React Frontend Development"
    # Implemented: templates/playbooks/detail.html (quick-stat-link); integration:
    # test_playbook_view_quick_stats_clickable.py, test_playbook_view_quick_stats_icons.py

  @completed
  Scenario: FOB-PLAYBOOKS-VIEW_PLAYBOOK-26 Clicking a Quick Stats tile opens the scoped list ✅ IMPLEMENTED
    Given Maria is on the playbook detail page for "React Frontend Development"
    When she clicks the "Activities" tile in Quick Stats
    Then she navigates to /playbooks/<pk>/activities/
    And she sees only activities that belong to "React Frontend Development"
    And the page header indicates the playbook context
    # Repeat acceptance for: Workflows, Phases, Artifacts, Agents, Skills, Rules
    # Implemented: same as 25 plus activity_list_for_playbook, agent_list_for_playbook,
    # playbook-scoped skills/rules URLs, artifact_list with playbook_id

# =============================================================================
# IMPLEMENTATION STATUS (as of 2025-11-28)
# =============================================================================
#
# COMPLETED SCENARIOS:
# - FOB-PLAYBOOKS-VIEW_PLAYBOOK-05: Workflows list in Overview ✅
# - FOB-PLAYBOOKS-VIEW_PLAYBOOK-07: Add workflow button ✅
# - FOB-PLAYBOOKS-VIEW_PLAYBOOK-16: Edit button ✅
# - FOB-PLAYBOOKS-VIEW_PLAYBOOK-18: Export to JSON ✅
# - FOB-PLAYBOOKS-VIEW_PLAYBOOK-19: Duplicate playbook ✅
# - FOB-PLAYBOOKS-VIEW_PLAYBOOK-20: Toggle status ✅
# - FOB-PLAYBOOKS-VIEW_PLAYBOOK-25: Quick Stats clickable drill-downs ✅ (2026-04-30)
# - FOB-PLAYBOOKS-VIEW_PLAYBOOK-26: Quick Stats → scoped entity lists ✅ (2026-04-30)
#
# INTEGRATION ENHANCEMENTS (Not in original spec):
# - Workflows are clickable (link to workflow_detail)
# - Quick edit button on each workflow
# - "Manage" button to go to full workflow list
# - Empty state with "Create First Workflow" button
# - Workflow order badges (#1, #2, etc.)
# - Global workflows overview accessible from navbar
#
# TESTS:
# - Playbook EDIT: 11 integration tests ✅
# - Playbook VIEW Phase 1: 9 tests ✅
# - Playbook VIEW Phase 2: 5 tests ✅
# - Workflows CRUDV: 40 tests ✅
# - Quick Stats drill-down / playbook-scoped lists: integration ✅ (see test_playbook_view_quick_stats_clickable,
#   test_activity_list_for_playbook, test_agent_list_for_playbook)
#
# MISSING TESTS:
# ⚠️  No playbook LIST tests found!
# ⚠️  Should implement tests from playbooks-list-find.feature
#
# DEFERRED SCENARIOS (Future Implementation):
# - FOB-PLAYBOOKS-VIEW_PLAYBOOK-03: Quick Stats (phases, activities, artifacts, roles counts)
# - FOB-PLAYBOOKS-VIEW_PLAYBOOK-04: Tags display
# - FOB-PLAYBOOKS-VIEW_PLAYBOOK-06: Workflows tab (separate from Overview)
# - FOB-PLAYBOOKS-VIEW_PLAYBOOK-08-11: History tab and version comparison
# - FOB-PLAYBOOKS-VIEW_PLAYBOOK-12-13: Settings tab
# - FOB-PLAYBOOKS-VIEW_PLAYBOOK-17: Delete button (Issue #31)
# - FOB-PLAYBOOKS-VIEW_PLAYBOOK-23: Phases integration (when Phase model exists)
#

Feature: FOB-PLAYBOOKS-VIEW_MAP-1 Playbook Map
  As a methodology author or practitioner (Maria)
  I want to see a playbook as a grid of phases and workflows
  So that I can plan a phase and check that the work connects

  # Status: proposed target state (BPE-08), awaiting approval. Not implemented.
  # Design reference: /mockups/playbook-map/ (DEBUG only)
  # Links:
  #   activity A -> B  when B consumes an artifact A produces, or A is B's predecessor
  #   artifact X -> Y  when one activity consumes X and produces Y
  # List order inside a workflow never creates a link.

  Background:
    Given Maria is authenticated in FOB
    And the playbook "FeatureFactory" has phases, workflows, activities and artifacts


  Scenario: FOB-PLAYBOOKS-VIEW_MAP-01 Open the map from the playbook page
    Given Maria is on the playbook detail page for "FeatureFactory"
    When she clicks [Playbook Map] in the header action bar
    Then she lands on /playbooks/<pk>/map/
    And [Content Browser] is still available and unchanged


  Scenario: FOB-PLAYBOOKS-VIEW_MAP-02 Phases are rows and workflows are columns
    When Maria opens the map
    Then there is one row per phase in phase order
    And there is one column per workflow in workflow order
    And each activity appears once, in the cell of its phase and its workflow
    And activities inside a cell are listed in activity order


  Scenario: FOB-PLAYBOOKS-VIEW_MAP-03 A workflow spanning several phases fills several rows
    Given the workflow "Test" has activities in "Elaboration" and "Construction"
    When Maria opens the map
    Then the "Test" column has activities in both rows


  Scenario: FOB-PLAYBOOKS-VIEW_MAP-04 Empty phases and unphased activities stay visible
    Given the phase "Operations" has no activities
    And one activity has no phase
    When Maria opens the map
    Then "Operations" is shown as a thin row reading "No activities"
    And a last row "No phase" holds the unphased activity


  Scenario: FOB-PLAYBOOKS-VIEW_MAP-05 Switch between Activities and Artifacts
    Given Maria is on the map in the Activities view
    When she selects [Artifacts]
    Then each artifact appears once, in the cell of the activity that produces it
    And the URL keeps the chosen view so it can be shared


  Scenario: FOB-PLAYBOOKS-VIEW_MAP-06 Focus one phase
    When Maria chooses "Elaboration" in the Phase filter
    Then only workflows with activities in "Elaboration" remain as columns
    And the other phases collapse to a thin row with their activity count
    And the URL keeps the chosen phase


  Scenario: FOB-PLAYBOOKS-VIEW_MAP-07 Planning sheet for the focused phase
    Given Maria has focused the phase "Elaboration"
    Then the side panel lists "Do" with the phase's activities grouped by workflow
    And "Create" with the artifacts those activities produce, marking required ones
    And "Bring" with artifacts consumed here but produced in an earlier phase, with the producing activity
    And the sheet is read-only with no progress tracking


  Scenario: FOB-PLAYBOOKS-VIEW_MAP-08 Selecting a card shows its links
    When Maria selects the card "Write Feature Files"
    Then arrows are drawn to and from that card only
    And unrelated cards are dimmed
    And the side panel lists what it needs and what it feeds
    And pressing Escape clears the selection


  Scenario: FOB-PLAYBOOKS-VIEW_MAP-09 Optional inputs look different from required ones
    Given a selected activity has one required and one optional input
    Then the required link is a solid line
    And the optional link is a dashed line


  Scenario: FOB-PLAYBOOKS-VIEW_MAP-10 Needs attention list
    When Maria opens the map with no card or phase selected
    Then the side panel "Needs attention" counts and lists:
      | finding                   | rule                                                              |
      | Isolated activity         | no artifact input or output, no predecessor and no successor      |
      | Unused artifact           | no activity consumes it                                           |
      | Required input arrives later | produced in a later phase than the consumer and marked required |
      | Dependency loop           | a cycle of required inputs or predecessors                        |
      | No phase                  | an activity without a phase                                       |
    And selecting a finding highlights the card on the grid


  Scenario: FOB-PLAYBOOKS-VIEW_MAP-11 Optional later input is feedback, not a problem
    Given an optional input is produced in a later phase than its consumer
    Then it is listed under "Feedback loops"
    And it is not counted in "Needs attention"


  Scenario: FOB-PLAYBOOKS-VIEW_MAP-12 Open the full page of a card
    Given Maria has selected a card
    When she clicks [Open]
    Then the activity or artifact detail opens in the side detail panel


  Scenario: FOB-PLAYBOOKS-VIEW_MAP-13 Playbook with nothing to map
    Given the playbook has no activities
    When Maria opens the map
    Then she sees "Nothing to map yet" and a link back to the playbook


  Scenario: FOB-PLAYBOOKS-VIEW_MAP-15 Compact mode shows the whole shape
    Given Maria is on the map
    When she turns on [Compact]
    Then cards show only the activity reference code
    And the name is available on hover


  Scenario: FOB-PLAYBOOKS-VIEW_MAP-14 Guest reads a public released playbook
    Given Bob is not logged in
    And the playbook is Public and Released
    When Bob opens /playbooks/<pk>/map/
    Then the map renders read-only
    But for a private playbook the response is HTTP 404

Feature: FOB-PLAYBOOKS-VIEW_MAP-1 Plan a phase and trace playbook flow
  Scenario: Plan Inception in Edda
    When I select Inception on the Playbook Map
    Then its activities are grouped by Envision the System, Define Architecture and Test Automation Framework
    And I can inspect the artifacts produced by those activities and their required flags
    And switching to Artifacts keeps Inception selected

  Scenario: Inspect ESM-06 Create Mockups
    When I select ESM-06
    Then I see ESM-05 Write Feature Files as a predecessor
    And its consumed artifacts include User Journey, IA Guidelines and Screen Flow / Dialogue Map
    And its produced artifacts include HTML Mockups and HTML Mockups Template

  Scenario: Follow HTML Mockups across phases
    When I trace HTML Mockups in Activities view
    Then I see ESM-06 in Inception, EST-06 in Elaboration and BPE-08 in Construction
    And the arrow to EST-06 is optional
    And the arrow to BPE-08 is required
    When I select HTML Mockups in Artifacts view
    Then I can follow each recorded consumer by activity name

  Scenario: Inspect disconnected work
    When I choose Check flow
    Then an activity with no predecessor, successor, input or output is listed
    And HTML Mockups Template is listed as having no recorded consumer
    And ESM-06 remains connected through its outputs

  Scenario: Locate activities without a phase
    When I select Entire playbook
    Then Manage Iteration appears as a workflow
    And its activities without a phase appear in No phase

  Scenario: Protect access
    Given a guest opens a public released playbook
    Then its map uses the guest read policy
    And a private playbook map returns 404

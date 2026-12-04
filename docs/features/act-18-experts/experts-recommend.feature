@experts @karma
Feature: FOB-EXPERT-RECOMMEND-1 Recommend a contributor via visitor mailto

  Background:
    Given the CEDAR-RFP-01 baseline dataset

  @wip
  Scenario: EXPERTS-RECOMMEND-01 Guest opens Recommend with empty To
    Given Bob is an anonymous visitor
    When he opens "/experts/?category=design"
    Then card "experts-card-mrodriguez" has a Recommend mailto with empty recipient
    And the mailto subject is "My recommendation: Maria Rodriguez"
    And the mailto body contains the public profile link and not the expert email

  @wip
  Scenario: EXPERTS-RECOMMEND-02 Elena shares the same Recommend contract
    Given Elena is authenticated
    When she opens "/experts/?category=design"
    Then card "experts-card-mrodriguez" has a Recommend mailto with empty recipient
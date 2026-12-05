@experts
Feature: FOB-EXPERT-RECOMMEND-1 Recommend a public expert
  Recommend opens the visitor's mail client. Mimir does not send the message.
  Guests and signed-in visitors use the same empty-To mailto.

  Background:
    Given the CEDAR-RFP-01 baseline dataset

  Scenario: EXPERT-RECOMMEND-01 Open an empty-To mailto on the list and the profile
    Given Elena is authenticated
    When Elena opens "/experts/?category=design"
    And Elena opens "/experts/mrodriguez/"
    Then Maria's Recommend subject is "My recommendation: Maria Rodriguez"
    And Maria's Recommend body contains "Maria Rodriguez maintains Accessibility Audit Playbook"
    And Maria's Recommend body contains "/experts/mrodriguez/"
    And Maria's Recommend body does not contain "Karma:"
    And Maria's Recommend body does not contain "maria.rodriguez@example.com"
    And Maria's Recommend link has an empty To
    Given Bob is an anonymous visitor
    When Bob opens "/experts/mrodriguez/"
    Then Maria's Recommend link has an empty To

  Scenario: EXPERT-RECOMMEND-02 Keep Recommend when email sharing is off
    Given Maria is listed on Experts and has turned off "Share my email for Reach out"
    When Elena opens "/experts/?category=design"
    Then card "experts-card-mrodriguez" is present
    And Maria's Recommend link has an empty To

  Scenario: EXPERT-RECOMMEND-03 Choose a category from the compact pills
    When Elena opens "/experts/"
    Then the first category pill is "All categories" and links to "/experts/?category=all"
    And the "Development" category is current
    When Elena opens "/experts/?category=all"
    Then the "All categories" category is current
    And the leaderboard shows five ranked cards
    When Elena opens "/experts/?category=unrecognized"
    Then the "Development" category is current

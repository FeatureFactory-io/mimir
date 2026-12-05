@mcp @experts
Feature: FOB-EXPERTS-MCP-1 Read the public Experts directory
  Token auth only. The caller is the token user. These reads do not award Karma.
  Someone who turned Show me on Experts off is absent from every tool.

  Background:
    Given the CEDAR-RFP-01 baseline dataset

  Scenario: EXPERTS-MCP-01 List every listed expert in a category
    When Elena calls list_experts for "design"
    Then the expert tool result includes "mrodriguez"
    And the expert tool result includes "tmartin"
    And the expert tool result has more than five experts
    And Karma totals are unchanged by the expert tool call

  Scenario: EXPERTS-MCP-02 Search listed experts by public summary text
    When Elena calls search_experts for "keyboard" in "all"
    Then the expert tool result includes "mrodriguez"

  Scenario: EXPERTS-MCP-03 Return email only when sharing is on
    When Elena calls get_expert for "mrodriguez"
    Then the expert tool profile includes "maria.rodriguez@example.com"
    And the expert tool profile includes a Recommend mailto
    Given Maria is listed on Experts and has turned off "Share my email for Reach out"
    When Elena calls get_expert for "mrodriguez"
    Then the expert tool profile omits the email address
    And the expert tool profile includes a Recommend mailto

  Scenario: EXPERTS-MCP-04 Omit an expert who left the board
    Given Maria has positive Karma and turns off "Show me on Experts"
    When Elena calls list_experts for "design"
    Then the expert tool result omits "mrodriguez"
    When Elena calls search_experts for "keyboard" in "all"
    Then the expert tool result omits "mrodriguez"
    When Elena calls get_expert for "mrodriguez"
    Then the expert tool reports not found
    And Karma totals are unchanged by the expert tool call

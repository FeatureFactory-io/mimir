@mcp @experts
Feature: FOB-EXPERTS-MCP-1 Read listed experts through token-authenticated tools

  Background:
    Given the CEDAR-RFP-01 baseline dataset
    And Elena has a valid API token

  @wip
  Scenario: EXPERTS-MCP-01 List every listed Design expert without the web cap
    When Elena calls list_experts for category "design"
    Then at least six listed Design experts are returned including "mrodriguez"

  @wip
  Scenario: EXPERTS-MCP-02 Respect board and email privacy flags
    Given Maria turns off "Show me on Experts"
    When Elena calls search_experts for "accessibility" in category "design"
    Then "mrodriguez" is absent from the results
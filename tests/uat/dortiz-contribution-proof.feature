@manual @uat @dortiz-contribution-proof
Feature: UAT Daniel Ortiz contributions change Karma and the public profile
  Prove three contributions for dortiz against the live dev database and the
  Anthropic key already in .env. Do not print the key.
  Runner: tests/uat/run_dortiz_contribution_proof.py
  BASE_URL: http://127.0.0.1:8000

  Scenario: UAT-DORTIZ-01 Release, submit a PIP, and extend the playbook
    Given Daniel Ortiz (dortiz) is the actor on the live mimir.db
    And GALDR_USE_ANTHROPIC is true because ANTHROPIC_API_KEY is set
    And the live model is claude-sonnet-5-5
    When a new public draft playbook is created with one workflow
    And that playbook is released
    Then Daniel's Karma increases by the first-release award
    When Daniel submits a PIP that adds an activity on that released playbook
    Then Galdr calls Anthropic and rewrites contribution_summary
    When staff accepts that PIP
    Then the activity exists on the playbook and Karma increases again
    And a second Anthropic refresh mentions the extension in the profile

  # Ran 2026-12-04 against mimir.db with claude-sonnet-5-5.
  # .env GALDR_MODEL=claude-sonnet-4-5 is not a live model id (HTTP 404).
  # claude-sonnet-5-5 rejects temperature, so the adapter retries without it.
  # Release: playbook 6304 UAT Design Token Contrast, public, Karma +5000 (6900 → 11900).
  # PIP 4 submitted and Galdr reviewed it. Staff accepted the ADD Activity.
  # Extension: activity "Check token contrast" is on the playbook; version 1.0 → 2.0; Karma +500 (11900 → 12400).
  # Profile now names Design System Review, UAT Design Token Contrast, and Check token contrast.
  # summary_status=success. Karma remains 12400.

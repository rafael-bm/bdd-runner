Feature: BDD runner health
  Scenario: Project test setup works
    Given the project is configured for pytest-bdd
    When the test suite executes
    Then the BDD scenario passes


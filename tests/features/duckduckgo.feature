Feature: DuckDuckGo homepage
  Scenario Outline: Search using multiple terms
    Given the browser is ready
    When I open the DuckDuckGo homepage
    And I search for "<search_term>"
    Then I should see the DuckDuckGo page title
    And I should see results for "<search_term>"
    When I open the Images results
    Then I should see the Images results page
    When I click the first available image result
    Then the image experience should react to my click

    Examples:
      | search_term   |
      | vintage cars  |
      | coffee tables |



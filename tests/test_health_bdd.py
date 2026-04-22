from pytest_bdd import given, scenarios, then, when

scenarios("health.feature")


@given("the project is configured for pytest-bdd", target_fixture="state")
def configured_state() -> dict[str, str]:
    return {}


@when("the test suite executes")
def run_suite(state: dict[str, str]) -> None:
    state["status"] = "ok"


@then("the BDD scenario passes")
def assert_passed(state: dict[str, str]) -> None:
    assert state["status"] == "ok"


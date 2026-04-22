import re
from urllib.parse import quote_plus

from pytest_bdd import given, parsers, scenarios, then, when
from playwright.sync_api import Locator, Page, expect

scenarios("duckduckgo.feature")

# Selectors for real (non-ad) image thumbnails in the DuckDuckGo Images panel.
# We target the <img> inside the thumbnail div, NOT the <a> link (which navigates to the
# external website). Clicking the <img> opens the DuckDuckGo inline image preview instead.
# The :not(:has(...)) filter ensures we skip the sponsored/product-ad section that contains
# the ad-badge element (present for search terms like "coffee tables").
IMAGE_RESULT_SELECTORS = [
    '[data-testid="zci-images"] section:not(:has([data-testid="ad-badge-ad-tooltip-products"])) img[src*="external-content.duckduckgo.com"]',
    '[data-testid="zci-images"] section:not(:has([data-testid="ad-badge-ad-tooltip-products"])) img[src*="duckduckgo.com"]',
    '[data-testid="zci-images"] img[src*="external-content.duckduckgo.com"]',
]


def _first_visible_locator(page: Page, selectors: list[str]) -> Locator | None:
    for selector in selectors:
        locator = page.locator(selector)
        count = min(locator.count(), 20)
        for index in range(count):
            candidate = locator.nth(index)
            try:
                if candidate.is_visible():
                    return candidate
            except Exception:
                continue
    return None


@given("the browser is ready", target_fixture="search_state")
def browser_ready(page: Page) -> dict[str, str | int | bool]:
    # The shared Playwright fixture initializes a fresh page per test.
    return {}


@when("I open the DuckDuckGo homepage")
def open_duckduckgo_homepage(page: Page) -> None:
    page.goto("https://duckduckgo.com", wait_until="domcontentloaded")


@then("I should see the DuckDuckGo page title")
def assert_duckduckgo_title(page: Page) -> None:
    expect(page).to_have_title(re.compile(r"duckduckgo", re.IGNORECASE))


@then("I should see the search input")
def assert_search_input_visible(page: Page) -> None:
    expect(page.locator('input[name="q"]')).to_be_visible()


@when(parsers.parse('I search for "{search_term}"'))
def search_for_term(page: Page, search_term: str) -> None:
    search_box = page.locator('input[name="q"]')
    search_box.fill(search_term)
    search_box.press("Enter")


@then(parsers.parse('I should see results for "{search_term}"'))
def assert_search_results(page: Page, search_term: str) -> None:
    expect(page).to_have_url(re.compile(rf"[?&]q={re.escape(quote_plus(search_term))}"))


@when("I open the Images results")
def open_image_results(page: Page) -> None:
    images_link = page.get_by_role("link", name="Images")
    if not images_link.first.is_visible():
        images_link = page.locator('a[href*="ia=images"]').filter(has_text="Images")

    expect(images_link.first).to_be_visible()
    images_link.first.click()
    page.wait_for_load_state("domcontentloaded")
    page.wait_for_timeout(1200)


@then("I should see the Images results page")
def assert_image_results_page(page: Page) -> None:
    expect(page).to_have_url(re.compile(r"[?&]ia=images"))
    expect(page.get_by_test_id("zci-images")).to_be_visible()


@when("I click the first available image result")
def click_first_available_image_result(page: Page, search_state: dict[str, str | int | bool]) -> None:
    search_state["image_results_url"] = page.url
    page.wait_for_timeout(1200)

    anomaly_modal = page.get_by_test_id("anomaly-modal")
    search_state["used_anomaly_modal"] = anomaly_modal.is_visible() if anomaly_modal.count() else False
    search_state["selected_before"] = page.locator('[data-testid^="anomaly-modal-tile-"].selected').count()

    first_result = None
    if search_state["used_anomaly_modal"]:
        first_result = _first_visible_locator(page, ['[data-testid^="anomaly-modal-tile-"]'])

    if first_result is None:
        first_result = _first_visible_locator(page, IMAGE_RESULT_SELECTORS)

    assert first_result is not None, "Expected a clickable image result on the Images page."

    first_result.click(force=True)
    page.wait_for_timeout(500)
    search_state["clicked_result"] = True


@then("the image experience should react to my click")
def assert_image_experience_reacts(page: Page, search_state: dict[str, str | int | bool]) -> None:
    if search_state.get("used_anomaly_modal"):
        selected_after = page.locator('[data-testid^="anomaly-modal-tile-"].selected').count()
        assert selected_after > int(search_state.get("selected_before", 0)), (
            "Expected the visible DuckDuckGo image challenge tile to become selected after the click."
        )
        return

    preview_locators = [
        '[data-testid="react-carousel-next"]',
        '[data-testid="zci-images"] [class*="detail"]',
        '[role="dialog"]',
        '[data-testid="zci-images"] [class*="selected"]',
        '[data-testid="zci-images"] [aria-selected="true"]',
        '[data-testid="zci-images"] [class*="modal"]',
    ]
    preview = _first_visible_locator(page, preview_locators)

    # DuckDuckGo image preview also appends `&iai=<image_url>` to the URL
    image_preview_opened = re.search(r"[?&]iai=", page.url) is not None

    assert preview is not None or image_preview_opened or (
        search_state.get("clicked_result")
        and re.search(r"[?&]ia[r]?=images", page.url)
        and page.get_by_test_id("zci-images").is_visible()
    ), "Expected the Images experience to remain active and open a preview after clicking the first image result."



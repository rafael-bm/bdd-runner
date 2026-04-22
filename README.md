# bdd-runner

Minimal Python project configured with `pytest`, `pytest-bdd`, and a simple Playwright browser test.

## Setup

```zsh
uv sync --extra dev
uv run playwright install chromium
```

## Run tests

```zsh
uv run pytest
```

## Browser behavior

Playwright reads values from `.env`:

- `PLAYWRIGHT_HEADLESS=false` (default): opens Chromium UI during tests
- `PLAYWRIGHT_SLOW_MO_MS=200`: slows each Playwright action in milliseconds

You can override values for one run:

```zsh
PLAYWRIGHT_HEADLESS=true PLAYWRIGHT_SLOW_MO_MS=0 uv run pytest
```

## Artifacts

Screenshots are always written to a stable folder: `out/playwright/`.

The folder is recreated on each test session, so CI can collect artifacts from a predictable path.

An HTML report is also generated at `out/playwright/report.html` with screenshots grouped by test,
including pass/fail status, duration, and thumbnail previews for each step.

Example screenshot names include the test id and step number:

- `tests_test_duckduckgo_playwright.py__test_homepage_loads_with_search_input__1_the_browser_is_ready.png`
- `tests_test_duckduckgo_playwright.py__test_homepage_loads_with_search_input__2_i_open_the_duckduckgo_homepage.png`

```zsh
ls out/playwright
open out/playwright/report.html
```


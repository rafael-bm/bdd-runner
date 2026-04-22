from __future__ import annotations

from datetime import datetime
import html
import json
import os
from pathlib import Path
import re
import shutil

import pytest
from dotenv import load_dotenv
from playwright.sync_api import Browser, Page, TimeoutError as PlaywrightTimeoutError, sync_playwright

load_dotenv()

TEST_REPORTS: dict[str, dict[str, float | str]] = {}
STEP_DETAILS: dict[str, list[dict[str, str]]] = {}


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    value = os.getenv(name)
    if value is None:
        return default
    try:
        return max(0, int(value.strip()))
    except ValueError:
        return default


def _safe_nodeid(nodeid: str) -> str:
    return (
        nodeid.replace("::", "__")
        .replace("/", "_")
        .replace("\\", "_")
        .replace("[", "_")
        .replace("]", "")
    )


def _safe_label(value: str) -> str:
    return re.sub(r"[^a-zA-Z0-9]+", "_", value).strip("_").lower()


def _parse_screenshot_name(filename: str) -> tuple[str, int, str] | None:
    match = re.search(r"__(\d+)_([^/]+)\.png$", filename)
    if not match:
        return None
    test_id = filename[: match.start()]
    step_index = int(match.group(1))
    step_name = match.group(2)
    return test_id, step_index, step_name


def _display_test_name(test_id: str) -> str:
    # Extract scenario name and parameter from test_id
    # Format: tests_test_duckduckgo_playwright.py__test_search_using_multiple_terms_coffee tables
    # Parts: [file] __ [scenario]_[param]
    parts = test_id.split("__", 1)
    if len(parts) != 2:
        return test_id

    # Extract filename without .py and clean it
    file_part = parts[0]
    if file_part.startswith("tests_"):
        file_part = file_part[6:]  # Remove "tests_"
    if file_part.endswith("_playwright.py"):
        file_part = file_part[:-14]  # Remove "_playwright.py"
    file_part = file_part.replace("_", " ").title()

    # Extract scenario and param
    scenario_part = parts[1]
    # Replace underscores with spaces and capitalize
    scenario_part = scenario_part.replace("_", " ").title()

    return f"{file_part} › {scenario_part}"


def _display_step_caption(step_name: str) -> str:
    caption = step_name.replace("_", " ").strip()
    if caption:
        caption = caption[0].upper() + caption[1:]

    replacements = {
        "duckduckgo": "DuckDuckGo",
    }
    for source, target in replacements.items():
        caption = re.sub(source, target, caption, flags=re.IGNORECASE)

    return caption


def _build_html_report(artifacts_dir: Path) -> None:
    screenshots = sorted(artifacts_dir.glob("*.png"), key=lambda path: path.name)
    grouped: dict[str, list[tuple[int, str, str]]] = {}

    for image_path in screenshots:
        parsed = _parse_screenshot_name(image_path.name)
        if parsed is None:
            continue
        test_id, step_index, step_name = parsed
        grouped.setdefault(test_id, []).append((step_index, step_name, image_path.name))

    for steps in grouped.values():
        steps.sort(key=lambda item: item[0])

    sections: list[str] = []
    stats = {"passed": 0, "failed": 0, "skipped": 0, "total_duration": 0.0}

    for test_id in sorted(grouped):
        report = TEST_REPORTS.get(test_id, {})
        status = str(report.get("status", "unknown")).lower()
        duration = float(report.get("duration", 0.0))
        stats["total_duration"] += duration
        
        if status == "passed":
            stats["passed"] += 1
        elif status == "failed":
            stats["failed"] += 1
        elif status == "skipped":
            stats["skipped"] += 1
        
        status_label = {
            "passed": "PASS",
            "failed": "FAIL",
            "skipped": "SKIP",
        }.get(status, "UNKNOWN")
        
        # Build BDD steps section
        steps_html = "<div class='bdd-steps'>"
        step_details = STEP_DETAILS.get(test_id, [])
        for step_detail in step_details:
            keyword = step_detail["keyword"]
            text = step_detail["text"]
            steps_html += f"<div class='bdd-step'><span class='bdd-keyword'>{html.escape(keyword)}</span> {html.escape(text)}</div>"
        steps_html += "</div>"
        
        # Build screenshot thumbnails
        rows = []
        for step_index, step_name, image_name in grouped[test_id]:
            caption = f"{step_index}. {_display_step_caption(step_name)}"
            rows.append(
                "<div class='step'>"
                f"<img src='{html.escape(image_name)}' alt='{html.escape(caption)}' loading='lazy' data-test-id='{html.escape(test_id)}' />"
                f"<div class='step-caption'>{html.escape(caption)}</div>"
                "</div>"
            )
        
        sections.append(
            "<section class='test'>"
            "<div class='test-header'>"
            f"<h2>{html.escape(_display_test_name(test_id))}</h2>"
            f"<span class='status {html.escape(status)}'>{html.escape(status_label)}</span>"
            f"<span class='duration'>{duration:.2f}s</span>"
            "</div>"
            f"{steps_html}"
            f"<div class='screenshots'>{(''.join(rows) if rows else '')}</div>"
            "</section>"
        )

    total_tests = stats["passed"] + stats["failed"] + stats["skipped"]
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    js_script = (
        "let currentTestImages=[];let currentIndex=0;"
        "function openModal(imgElement){const testId=imgElement.getAttribute('data-test-id');currentTestImages=Array.from(document.querySelectorAll('img[data-test-id=\"'+testId+'\"]'));currentIndex=currentTestImages.indexOf(imgElement);updateModalImage();const modal=document.getElementById('modal');modal.classList.add('active')}"
        "function closeModal(){const modal=document.getElementById('modal');modal.classList.remove('active')}"
        "function updateModalImage(){if(currentTestImages.length===0)return;const img=currentTestImages[currentIndex];document.getElementById('modal-image').src=img.src;document.getElementById('modal-image').alt=img.alt;document.getElementById('image-counter').textContent=(currentIndex+1)+' / '+currentTestImages.length;document.getElementById('prev-btn').disabled=currentIndex===0;document.getElementById('next-btn').disabled=currentIndex===currentTestImages.length-1;}"
        "function nextImage(){if(currentIndex<currentTestImages.length-1){currentIndex++;updateModalImage()}}"
        "function prevImage(){if(currentIndex>0){currentIndex--;updateModalImage()}}"
        "document.addEventListener('DOMContentLoaded',function(){document.querySelectorAll('.step img').forEach(function(img){img.addEventListener('click',function(){openModal(img)})});document.getElementById('close-btn').addEventListener('click',closeModal);document.getElementById('next-btn').addEventListener('click',nextImage);document.getElementById('prev-btn').addEventListener('click',prevImage);document.getElementById('modal').addEventListener('click',function(e){if(e.target===this)closeModal()});document.addEventListener('keydown',function(e){const modal=document.getElementById('modal');if(modal.classList.contains('active')){if(e.key==='Escape')closeModal();else if(e.key==='ArrowRight')nextImage();else if(e.key==='ArrowLeft')prevImage()}})});"
    )

    content = (
        "<!doctype html><html><head><meta charset='utf-8' />"
        "<title>BDD Test Report</title>"
        "<style>"
        "body{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Oxygen,Ubuntu,Cantarell,sans-serif;margin:0;padding:32px;background:#f5f7fa;color:#2c3e50}"
        "header{background:#fff;border-radius:12px;padding:32px;margin-bottom:32px;box-shadow:0 2px 8px rgba(0,0,0,0.1)}"
        "h1{margin:0 0 8px 0;font-size:28px;color:#1a202c}"
        ".header-meta{display:flex;justify-content:space-between;align-items:center;margin-top:16px;padding-top:16px;border-top:1px solid #e2e8f0;font-size:13px;color:#718096}"
        ".stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:16px;margin:24px 0 0 0}"
        ".stat-card{background:#f8fafc;border-radius:8px;padding:16px;text-align:center;border-left:4px solid #cbd5e0}"
        ".stat-card.passed{border-left-color:#10b981}"
        ".stat-card.failed{border-left-color:#ef4444}"
        ".stat-card.skipped{border-left-color:#f59e0b}"
        ".stat-value{font-size:24px;font-weight:bold;color:#1a202c}"
        ".stat-label{font-size:12px;color:#718096;margin-top:4px;text-transform:uppercase;letter-spacing:.5px}"
        ".test{background:#fff;border-radius:8px;padding:24px;margin-bottom:16px;box-shadow:0 1px 3px rgba(0,0,0,0.1)}"
        ".test-header{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-bottom:16px}"
        ".test-header h2{margin:0;font-size:18px;flex:1}"
        ".bdd-steps{background:#f8fafc;border-left:4px solid #3b82f6;padding:16px;margin-bottom:16px;border-radius:6px;font-family:Monaco,Menlo,'Ubuntu Mono',monospace;font-size:13px;line-height:1.6;color:#2d3748}"
        ".bdd-step{margin:6px 0;display:flex;gap:8px}"
        ".bdd-keyword{font-weight:bold;color:#3b82f6;min-width:50px}"
        ".screenshots{display:flex;flex-wrap:wrap;gap:10px;align-items:flex-start}"
        ".status{font-size:11px;font-weight:bold;padding:4px 10px;border-radius:6px;text-transform:uppercase;letter-spacing:.5px}"
        ".status.passed{background:#d1fae5;color:#065f46}"
        ".status.failed{background:#fee2e2;color:#991b1b}"
        ".status.skipped{background:#fef3c7;color:#92400e}"
        ".duration{font-size:12px;color:#718096;font-weight:500}"
        ".step{display:inline-flex;flex-direction:column;vertical-align:top;width:260px;margin:10px}"
        ".step-caption{margin-top:8px;font-size:13px;line-height:1.45;color:#6b7280;font-weight:400;word-break:break-word}"
        ".step img{width:240px;height:150px;object-fit:cover;object-position:top;border:1px solid #e2e8f0;border-radius:6px;background:#fff;cursor:pointer;transition:transform .2s,box-shadow .2s}"
        ".step img:hover{transform:scale(1.02);box-shadow:0 4px 12px rgba(0,0,0,0.15)}"
        "#modal{display:none;position:fixed;z-index:999;inset:0;background:rgba(2,6,23,.96);justify-content:center;align-items:center}"
        "#modal.active{display:flex}"
        "#modal-content{position:relative;display:flex;flex-direction:column;height:100vh;width:100vw;background:#020617}"
        "#modal-image-container{flex:1;display:flex;justify-content:center;align-items:flex-start;overflow-y:auto;overflow-x:hidden;width:100%;padding:0}"
        "#modal-image{width:calc(100% - 10rem);height:auto;object-fit:contain;margin:5rem 5rem;transform:none;box-shadow:none;cursor:default}"
        ".modal-controls{display:flex;gap:12px;justify-content:space-between;align-items:center;padding:1rem 1.25rem;background:linear-gradient(180deg,rgba(15,23,42,.98),rgba(15,23,42,.86));border-bottom:1px solid rgba(148,163,184,.18);backdrop-filter:blur(10px)}"
        ".modal-title{color:#e2e8f0;font-size:13px;font-weight:500;letter-spacing:.02em;flex:1;text-align:center}"
        "#prev-btn,#next-btn,#close-btn{appearance:none;border:1px solid rgba(148,163,184,.28);background:rgba(30,41,59,.88);color:#f8fafc;padding:.7rem 1rem;border-radius:999px;cursor:pointer;font-size:13px;font-weight:600;line-height:1;transition:all .18s ease;box-shadow:0 10px 24px rgba(15,23,42,.22)}"
        "#prev-btn:hover,#next-btn:hover,#close-btn:hover{transform:translateY(-1px);background:rgba(51,65,85,.98);border-color:rgba(148,163,184,.4)}"
        "#prev-btn:disabled,#next-btn:disabled{opacity:.35;cursor:not-allowed;transform:none;box-shadow:none}"
        "#close-btn{background:rgba(127,29,29,.9);border-color:rgba(248,113,113,.35)}"
        "#close-btn:hover{background:rgba(153,27,27,.98);border-color:rgba(252,165,165,.45)}"
        "</style></head><body>"
        "<header>"
        "<h1>🧪 BDD Test Report</h1>"
        "<div class='stats'>"
        f"<div class='stat-card'><div class='stat-value'>{total_tests}</div><div class='stat-label'>Total</div></div>"
        f"<div class='stat-card passed'><div class='stat-value'>{stats['passed']}</div><div class='stat-label'>Passed</div></div>"
        f"<div class='stat-card failed'><div class='stat-value'>{stats['failed']}</div><div class='stat-label'>Failed</div></div>"
        f"<div class='stat-card skipped'><div class='stat-value'>{stats['skipped']}</div><div class='stat-label'>Skipped</div></div>"
        f"<div class='stat-card'><div class='stat-value'>{stats['total_duration']:.1f}s</div><div class='stat-label'>Duration</div></div>"
        "</div>"
        "<div class='header-meta'>"
        f"<span>Generated: {html.escape(timestamp)}</span>"
        f"<span>Artifacts: <code>{html.escape(str(artifacts_dir))}</code></span>"
        "</div>"
        "</header>"
        f"{''.join(sections) if sections else '<p>No screenshots found.</p>'}"
        "<div id='modal'>"
        "<div id='modal-content'>"
        "<div class='modal-controls'>"
        "<button id='prev-btn'>← Previous</button>"
        "<span class='modal-title'><span id='image-counter'></span></span>"
        "<button id='next-btn'>Next →</button>"
        "<button id='close-btn'>Close ✕</button>"
        "</div>"
        "<div id='modal-image-container'><img id='modal-image' src='' alt='' /></div>"
        "</div>"
        "</div>"
        f"<script>{js_script}</script>"
        "</body></html>"
    )

    (artifacts_dir / "report.html").write_text(content, encoding="utf-8")


def _normalized_keyword(step) -> str:
    keyword = getattr(step, "keyword", "") or getattr(step, "type", "")
    return str(keyword).strip().lower().rstrip(":")


def _wait_until_page_ready(page: Page) -> None:
    # Give navigations a chance to finish before taking the artifact screenshot.
    try:
        page.wait_for_load_state("domcontentloaded", timeout=10_000)
    except PlaywrightTimeoutError:
        pass

    try:
        page.wait_for_load_state("networkidle", timeout=3_000)
    except PlaywrightTimeoutError:
        pass


@pytest.fixture(scope="session")
def artifacts_run_dir() -> Path:
    output_dir = Path("out") / "playwright"
    if output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    return output_dir


@pytest.fixture(scope="session")
def browser() -> Browser:
    headless = _env_bool("PLAYWRIGHT_HEADLESS", default=False)
    slow_mo_ms = _env_int("PLAYWRIGHT_SLOW_MO_MS", default=200)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=headless, slow_mo=slow_mo_ms)
        yield browser
        browser.close()


@pytest.fixture
def page(browser: Browser) -> Page:
    context = browser.new_context()
    page = context.new_page()
    try:
        yield page
    finally:
        context.close()


def pytest_bdd_before_scenario(request: pytest.FixtureRequest, feature, scenario) -> None:
    request.node._bdd_step_screenshot_index = 0
    request.node._bdd_last_primary_keyword = ""


def pytest_bdd_after_step(request: pytest.FixtureRequest, feature, scenario, step, step_func, step_func_args) -> None:
    keyword = _normalized_keyword(step)
    last_primary = getattr(request.node, "_bdd_last_primary_keyword", "")

    if keyword in {"given", "when", "then"}:
        effective_keyword = keyword
        request.node._bdd_last_primary_keyword = keyword
    elif keyword in {"and", "but"}:
        effective_keyword = last_primary
    else:
        effective_keyword = keyword

    # Store step details for report
    test_id = _safe_nodeid(request.node.nodeid)
    if test_id not in STEP_DETAILS:
        STEP_DETAILS[test_id] = []
    
    # Get the actual BDD keyword (Given, When, Then, And, But)
    actual_keyword = getattr(step, "keyword", "").strip()
    step_text = getattr(step, "name", "")
    STEP_DETAILS[test_id].append({
        "keyword": actual_keyword,
        "text": step_text,
        "has_screenshot": effective_keyword != "then" and _safe_label(step_text) != "the_browser_is_ready"
    })

    if effective_keyword == "then":
        return

    if _safe_label(step.name) == "the_browser_is_ready":
        return

    page: Page | None = step_func_args.get("page")
    if page is None:
        return

    artifacts_run_dir = request.getfixturevalue("artifacts_run_dir")
    step_index = getattr(request.node, "_bdd_step_screenshot_index", 0) + 1
    request.node._bdd_step_screenshot_index = step_index
    filename = (
        f"{_safe_nodeid(request.node.nodeid)}"
        f"__{step_index}_{_safe_label(step.name)}.png"
    )
    _wait_until_page_ready(page)
    page.screenshot(path=str(artifacts_run_dir / filename), full_page=True)


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    artifacts_dir = Path("out") / "playwright"
    if artifacts_dir.exists():
        _build_html_report(artifacts_dir)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo[None]):
    outcome = yield
    report = outcome.get_result()

    test_id = _safe_nodeid(report.nodeid)
    current = TEST_REPORTS.setdefault(test_id, {"status": "passed", "duration": 0.0})
    current["duration"] = float(current.get("duration", 0.0)) + report.duration

    if report.failed:
        current["status"] = "failed"
    elif report.skipped and current.get("status") != "failed":
        current["status"] = "skipped"



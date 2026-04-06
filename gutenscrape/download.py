import os
import re
from typing import Optional

from playwright.async_api import BrowserContext as AsyncBrowserContext
from playwright.async_api import async_playwright
from playwright.sync_api import BrowserContext, sync_playwright

from .models import Paper

_BLOCKED_RESOURCE_TYPES = {"image", "stylesheet", "font", "media"}
_ACM_PDF_URL = "https://dl.acm.org/doi/pdf/{}?download=true"
_UNSAFE_CHARS_RE = re.compile(r"[^\w\s-]")
_MULTI_SPACE_RE = re.compile(r"\s+")


def _safe_filename(title: str) -> str:
    name = _UNSAFE_CHARS_RE.sub("", title).strip()
    name = _MULTI_SPACE_RE.sub("_", name)
    return name[:80] + ".pdf"


# ---------------------------------------------------------------------------
# Sync
# ---------------------------------------------------------------------------

def download_pdf(
    paper: Paper,
    output_dir: str = ".",
    timeout_ms: int = 30000,
    context: Optional[BrowserContext] = None,
) -> Optional[str]:
    if not paper.doi:
        return None

    os.makedirs(output_dir, exist_ok=True)
    dest = os.path.join(os.path.abspath(output_dir), _safe_filename(paper.title))
    url = _ACM_PDF_URL.format(paper.doi)

    _owned = context is None
    if _owned:
        _pw = sync_playwright().start()
        _browser = _pw.firefox.launch(headless=True)
        context = _browser.new_context(accept_downloads=True)
        context.route(
            "**/*",
            lambda route: route.abort()
            if route.request.resource_type in _BLOCKED_RESOURCE_TYPES
            else route.continue_(),
        )

    page = context.new_page()
    try:
        with page.expect_download(timeout=timeout_ms) as dl:
            try:
                page.goto(url, wait_until="commit")
            except Exception:
                pass  # goto raises when the response is a file download, not a page
        dl.value.save_as(dest)
    finally:
        page.close()
        if _owned:
            _browser.close()
            _pw.stop()

    return dest


# ---------------------------------------------------------------------------
# Async
# ---------------------------------------------------------------------------

async def _async_block_route(route) -> None:
    if route.request.resource_type in _BLOCKED_RESOURCE_TYPES:
        await route.abort()
    else:
        await route.continue_()


async def download_pdf_async(
    paper: Paper,
    output_dir: str = ".",
    timeout_ms: int = 30000,
    context: Optional[AsyncBrowserContext] = None,
) -> Optional[str]:
    if not paper.doi:
        return None

    os.makedirs(output_dir, exist_ok=True)
    dest = os.path.join(os.path.abspath(output_dir), _safe_filename(paper.title))
    url = _ACM_PDF_URL.format(paper.doi)

    _owned = context is None
    if _owned:
        _pw = await async_playwright().start()
        _browser = await _pw.firefox.launch(headless=True)
        context = await _browser.new_context(accept_downloads=True)
        await context.route("**/*", _async_block_route)

    page = await context.new_page()
    try:
        async with page.expect_download(timeout=timeout_ms) as dl:
            try:
                await page.goto(url, wait_until="commit")
            except Exception:
                pass
        download = await dl.value
        await download.save_as(dest)
    finally:
        await page.close()
        if _owned:
            await _browser.close()
            await _pw.stop()

    return dest

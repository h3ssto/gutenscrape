import re
from typing import List, Optional

from .download import _BLOCKED_RESOURCE_TYPES, download_pdf, download_pdf_async
from .models import Paper
from .search import search_all, search_all_async

_DOI_RE = re.compile(r"^10\.\d{4,}/\S+")


def _doi_stub(doi: str) -> Paper:
    return Paper(title=doi, authors="", year=None, doi=doi)


def search(term: str, n: int = 5) -> List[Paper]:
    """Search for papers matching term. Returns up to n results as Paper objects."""
    return search_all(term, max_results=n)


def download(term: str, path: str = ".", timeout_ms: int = 30000) -> Optional[str]:
    """Download the best match for term to path. Returns the saved file path or None."""
    if _DOI_RE.match(term):
        return download_pdf(_doi_stub(term), path, timeout_ms=timeout_ms)
    papers = search_all(term, max_results=1)
    if not papers:
        return None
    return download_pdf(papers[0], path, timeout_ms=timeout_ms)


class Session:
    """Reusable Playwright session.  Start Playwright once, amortise the cost
    across multiple search / download calls.

    Usage::

        with gutenscrape.Session() as s:
            papers = s.search("BDD compilation")
            path   = s.download("10.1145/3123456.3123789")
    """

    def __enter__(self) -> "Session":
        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        try:
            self._browser = self._pw.firefox.launch(headless=True)
            self._context = self._browser.new_context(accept_downloads=True)
            self._context.route(
                "**/*",
                lambda route: route.abort()
                if route.request.resource_type in _BLOCKED_RESOURCE_TYPES
                else route.continue_(),
            )
        except Exception:
            self._pw.stop()
            raise
        return self

    def __exit__(self, *_) -> None:
        self._browser.close()
        self._pw.stop()

    def search(self, term: str, n: int = 5) -> List[Paper]:
        return search_all(term, max_results=n, context=self._context)

    def download(self, term: str, path: str = ".", timeout_ms: int = 30000) -> Optional[str]:
        if _DOI_RE.match(term):
            return download_pdf(_doi_stub(term), path, timeout_ms=timeout_ms, context=self._context)
        papers = search_all(term, max_results=1, context=self._context)
        if not papers:
            return None
        return download_pdf(papers[0], path, timeout_ms=timeout_ms, context=self._context)


class AsyncSession:
    """Async Playwright session for use from any async context.

    Starts Firefox once and reuses it across all operations, eliminating the
    per-call browser startup cost.  Unlike `Session`, it is safe to use from
    asyncio event loops and can serve concurrent callers via ``asyncio.gather``.

    Usage::

        async with gutenscrape.AsyncSession() as s:
            papers = await s.search("BDD compilation")
            path   = await s.download("10.1145/3123456.3123789")

        # Concurrent downloads
        async with gutenscrape.AsyncSession() as s:
            paths = await asyncio.gather(
                s.download("10.1145/aaa"),
                s.download("10.1145/bbb"),
                s.download("10.1145/ccc"),
            )
    """

    async def __aenter__(self) -> "AsyncSession":
        from playwright.async_api import async_playwright
        self._pw = await async_playwright().start()
        try:
            self._browser = await self._pw.firefox.launch(headless=True)
            self._context = await self._browser.new_context(accept_downloads=True)
            await self._context.route("**/*", self._block_route)
        except Exception:
            await self._pw.stop()
            raise
        return self

    async def __aexit__(self, *_) -> None:
        await self._browser.close()
        await self._pw.stop()

    @staticmethod
    async def _block_route(route) -> None:
        if route.request.resource_type in _BLOCKED_RESOURCE_TYPES:
            await route.abort()
        else:
            await route.continue_()

    async def search(self, term: str, n: int = 5) -> List[Paper]:
        return await search_all_async(term, max_results=n, context=self._context)

    async def download(self, term: str, path: str = ".", timeout_ms: int = 30000) -> Optional[str]:
        if _DOI_RE.match(term):
            return await download_pdf_async(_doi_stub(term), path, timeout_ms=timeout_ms, context=self._context)
        papers = await search_all_async(term, max_results=1, context=self._context)
        if not papers:
            return None
        return await download_pdf_async(papers[0], path, timeout_ms=timeout_ms, context=self._context)

import re
from difflib import SequenceMatcher
from typing import List, Optional
from urllib.parse import quote_plus

from bs4 import BeautifulSoup
from playwright.async_api import BrowserContext as AsyncBrowserContext
from playwright.async_api import Page as AsyncPage
from playwright.async_api import async_playwright
from playwright.sync_api import BrowserContext, Page, sync_playwright

from .models import Paper

_DIRECT_SEARCH_URL = "https://dl.acm.org/action/doSearch?AllField={query}&pageSize={limit}"
_BLOCKED_RESOURCE_TYPES = {"image", "stylesheet", "font", "media"}


# ---------------------------------------------------------------------------
# Shared HTML parsing (no Playwright dependency)
# ---------------------------------------------------------------------------

def _parse_acm_results(soup: BeautifulSoup, limit: int) -> List[Paper]:
    papers = []
    for item in soup.select(".issue-item")[:limit]:
        title_container = item.select_one(".issue-item__title, .hlFld-Title")
        if not title_container or not title_container.select_one("a"):
            continue
        title = title_container.get_text(separator=" ", strip=True)

        author_els = item.select(".loa__author-name, .hlFld-ContribAuthor a")
        authors = ", ".join(a.get_text(strip=True) for a in author_els[:3])
        if len(author_els) > 3:
            authors += " et al."

        year = None
        for span in item.select(".issue-item__detail li, .bookPubDate"):
            m = re.search(r"\b(19|20)\d{2}\b", span.get_text())
            if m:
                year = int(m.group())
                break

        doi = None
        doi_el = item.select_one("a[href*='/doi/']")
        if doi_el:
            href = doi_el.get("href", "")
            doi = href.split("/doi/", 1)[-1].lstrip("/")

        pdf_el = item.select_one("a.btn--pdf, a[href$='.pdf']")
        pdf_url = pdf_el["href"] if pdf_el else None

        venue = None
        venue_el = item.select_one(".issue-item__detail a, .epub-section__title")
        if venue_el:
            venue = _venue_shorthand(venue_el.get_text(strip=True))

        papers.append(Paper(
            title=title,
            authors=authors,
            year=year,
            doi=doi,
            pdf_url=pdf_url,
            venue=venue,
            source="ACM DL",
        ))

    return papers


# ---------------------------------------------------------------------------
# Sync
# ---------------------------------------------------------------------------

def _fetch_search_soup(page: Page, query: str, limit: int) -> BeautifulSoup:
    """Try the direct search URL first; fall back to homepage interaction on failure."""
    url = _DIRECT_SEARCH_URL.format(query=quote_plus(query), limit=limit)
    response = page.goto(url, wait_until="domcontentloaded")
    if response and response.ok:
        try:
            page.wait_for_selector(".issue-item", timeout=8000)
            return BeautifulSoup(page.content(), "html.parser")
        except Exception:
            pass  # no results rendered — fall through to safe path

    # Safe fallback: simulate a human search from the homepage
    page.goto("https://dl.acm.org/")
    page.locator("input[name='AllField']").first.fill(query)
    page.keyboard.press("Enter")
    page.wait_for_selector(".issue-item", timeout=15000)
    return BeautifulSoup(page.content(), "html.parser")


def search_acm_dl(query: str, limit: int = 5, context: Optional[BrowserContext] = None) -> List[Paper]:
    _owned = context is None
    if _owned:
        _pw = sync_playwright().start()
        _browser = _pw.firefox.launch(headless=True)
        context = _browser.new_context()
        context.route(
            "**/*",
            lambda route: route.abort()
            if route.request.resource_type in _BLOCKED_RESOURCE_TYPES
            else route.continue_(),
        )

    page = context.new_page()
    try:
        soup = _fetch_search_soup(page, query, limit)
    finally:
        page.close()
        if _owned:
            _browser.close()
            _pw.stop()

    return _parse_acm_results(soup, limit)


def search_all(query: str, max_results: int = 5, context: Optional[BrowserContext] = None) -> List[Paper]:
    papers = search_acm_dl(query, limit=max_results, context=context)
    return sorted(papers, key=lambda p: _score(query, p), reverse=True)


# ---------------------------------------------------------------------------
# Async
# ---------------------------------------------------------------------------

async def _async_block_route(route) -> None:
    if route.request.resource_type in _BLOCKED_RESOURCE_TYPES:
        await route.abort()
    else:
        await route.continue_()


async def _fetch_search_soup_async(page: AsyncPage, query: str, limit: int) -> BeautifulSoup:
    """Async counterpart of _fetch_search_soup."""
    url = _DIRECT_SEARCH_URL.format(query=quote_plus(query), limit=limit)
    response = await page.goto(url, wait_until="domcontentloaded")
    if response and response.ok:
        try:
            await page.wait_for_selector(".issue-item", timeout=8000)
            return BeautifulSoup(await page.content(), "html.parser")
        except Exception:
            pass

    await page.goto("https://dl.acm.org/")
    await page.locator("input[name='AllField']").first.fill(query)
    await page.keyboard.press("Enter")
    await page.wait_for_selector(".issue-item", timeout=15000)
    return BeautifulSoup(await page.content(), "html.parser")


async def search_acm_dl_async(
    query: str, limit: int = 5, context: Optional[AsyncBrowserContext] = None
) -> List[Paper]:
    _owned = context is None
    if _owned:
        _pw = await async_playwright().start()
        _browser = await _pw.firefox.launch(headless=True)
        context = await _browser.new_context()
        await context.route("**/*", _async_block_route)

    page = await context.new_page()
    try:
        soup = await _fetch_search_soup_async(page, query, limit)
    finally:
        await page.close()
        if _owned:
            await _browser.close()
            await _pw.stop()

    return _parse_acm_results(soup, limit)


async def search_all_async(
    query: str, max_results: int = 5, context: Optional[AsyncBrowserContext] = None
) -> List[Paper]:
    papers = await search_acm_dl_async(query, limit=max_results, context=context)
    return sorted(papers, key=lambda p: _score(query, p), reverse=True)


# ---------------------------------------------------------------------------
# Helpers shared by both paths
# ---------------------------------------------------------------------------

def _venue_shorthand(venue: str) -> str:
    # Use an existing all-caps acronym if present
    m = re.search(r"\b([A-Z]{2,}(?:\+\+)?(?:-\d+)?)\b", venue)
    if m:
        return m.group(1)
    # Fall back to initials of capitalised words
    stop = {"on", "of", "the", "and", "for", "in", "at", "to", "an", "a"}
    initials = "".join(
        w[0] for w in re.findall(r"[A-Z][a-z]+", venue) if w.lower() not in stop
    )
    return initials if len(initials) >= 2 else venue


def _normalize(title: str) -> str:
    return re.sub(r"[^a-z0-9]", "", title.lower())[:60]


def _score(query: str, paper: Paper) -> float:
    q = _normalize(query)
    t = _normalize(paper.title)
    if t.startswith(q):
        return 1.0
    q_tokens = set(re.findall(r"[a-z0-9]+", query.lower()))
    t_tokens = set(re.findall(r"[a-z0-9]+", paper.title.lower()))
    overlap = len(q_tokens & t_tokens) / len(q_tokens) if q_tokens else 0.0
    seq = SequenceMatcher(None, q, t[: len(q) + 10]).ratio()
    return max(overlap, seq)

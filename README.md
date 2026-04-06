# gutenscrape

Search for and download academic papers from the ACM Digital Library by title or DOI.

Quick CLI examples:

```
gutenscrape "Improving Deterministic BDD Compilation with Counting-Free Computation of Atomic Sets"
gutenscrape "10.1145/3748269.3748491" -o ~/papers
```

## Install

Requires Python 3.10+. Install the package and Playwright's Firefox runtime:

```bash
pip install -e .
playwright install firefox
```

Dependencies are declared in `pyproject.toml` and include `playwright`,
`beautifulsoup4`, `typer`, and `rich`.

This project exposes the console script `gutenscrape` (see `pyproject.toml`).

## CLI

```
gutenscrape [OPTIONS] TITLE
```

| Option | Default | Description |
|--------|---------|-------------|
| `-o`, `--output` | `.` | Directory to save the downloaded PDF |
| `--best` | off | Download top result without prompting |
| `-n` | `5` | Number of search results to show |

When a single result is found it downloads immediately. With multiple results an
interactive prompt lets you type a selection (`1`, `1,3`, `1-3`, `^2`). If no
results are found the tool exits with code 1.

---

## Python API

The package exposes a small, focused API in the top-level module:

- `search(term: str, n: int = 5) -> list[Paper]` — search ACM DL and return
  up to `n` `Paper` results.
- `download(term: str, path: str = '.', timeout_ms: int = 30000) -> Optional[str]`
  — download the best match for a title or a DOI. If `term` matches a DOI
  (`10.xxxx/...`) the function skips search and fetches the PDF directly.

`Paper` is a small dataclass with fields: `title`, `authors`, `year`, `doi`,
`arxiv_id`, `pdf_url`, `venue`, `source`.

### Session (sync)

`Session` starts Playwright once and reuses a browser context across multiple
calls, avoiding the per-call startup cost in the convenience functions above.

```python
import gutenscrape

with gutenscrape.Session() as s:
    papers = s.search("BDD compilation")
    path = s.download("10.1145/3580305.3599777", path="~/papers")
```

`Session` uses Playwright's sync API and must be created and used from the
same OS thread.

### AsyncSession (async)

`AsyncSession` is an async counterpart, safe to use from asyncio and suitable
for concurrent downloads via `asyncio.gather`.

```python
import asyncio
import gutenscrape

async def main():
    dois = [
        "10.1145/3580305.3599777",
        "10.1145/3597503.3608138",
    ]
    async with gutenscrape.AsyncSession() as s:
        paths = await asyncio.gather(*[s.download(doi) for doi in dois])

asyncio.run(main())
```

Both `Session` and `AsyncSession` expose `.search(...)` and `.download(...)`.

---

## How it works

### Search

The library first tries a direct ACM DL search-results URL. If that fails or
returns no results (e.g. CAPTCHA), it falls back to loading the homepage and
submitting the query like a human visitor.

Search results are parsed from the ACM HTML and ranked by token overlap and
sequence similarity; results are returned as `Paper` objects.

### Download

PDFs are fetched via `https://dl.acm.org/doi/pdf/<doi>?download=true` using a
Playwright-controlled Firefox instance. A real browser is required because
ACM DL uses CAPTCHAs and bot-detection that block headless HTTP-only clients.

If `download()` receives a bare DOI it skips the search step and navigates
directly to the PDF URL.

### Performance

- **Session / AsyncSession** — reuse a single browser context to amortise
  startup cost across many operations.
- **Resource blocking** — images, stylesheets, fonts, and media are intercepted
  and aborted to reduce page-load time.
- **Direct search URL** — when possible the direct search endpoint avoids
  homepage interaction and speeds up result retrieval.
- **Concurrent downloads** — `AsyncSession` supports concurrent downloads via
  `asyncio.gather`, limited by ACM DL's tolerance for simultaneous requests.

## Notes

- ACM DL may present CAPTCHAs or rate-limiting; results are not guaranteed.
- The intent of this tool is to ease automated retrieveal of open access papers and not to mass download works. Ethical responsibility lays with the user.
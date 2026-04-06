import re
import sys
from typing import Optional

import typer
from rich.console import Console
from rich.text import Text

from .download import download_pdf
from .models import Paper
from .search import search_all

# Monokai
_TITLE   = "bold #f8f8f2"
_MATCH   = "bold #f92672"
_AUTHORS = "#75715e"
_TAG     = "#66d9e8"
_INDEX   = "#75715e"
_PATH    = "#75715e"
_ERROR   = "#f92672"

console     = Console()
err_console = Console(stderr=True)
app = typer.Typer(add_completion=False, help="Download academic papers by title.")


def _parse_selection(s: str, total: int) -> Optional[list[int]]:
    """Parse a selection string into a list of 0-based indices.

    Supported syntax:
      1         single item
      1,2       multiple items
      1-3,5     ranges and individual items mixed
      ^3-5      all items except the given set
    """
    s = s.strip()
    negate = s.startswith("^")
    if negate:
        s = s[1:]

    indices: set[int] = set()
    for part in s.split(","):
        part = part.strip()
        m = re.fullmatch(r"(\d+)-(\d+)", part)
        if m:
            lo, hi = int(m.group(1)), int(m.group(2))
            indices.update(range(lo, hi + 1))
        elif re.fullmatch(r"\d+", part):
            indices.add(int(part))
        else:
            return None

    all_indices = set(range(1, total + 1))
    result = (all_indices - indices) if negate else indices
    if not result or not result.issubset(all_indices):
        return None
    return sorted(i - 1 for i in result)


def _format(paper: Paper, query: str) -> Text:
    t = Text(paper.title, style=_TITLE)
    for token in re.findall(r"[a-z0-9]+", query.lower()):
        t.highlight_regex(rf"(?i){re.escape(token)}", style=_MATCH)
    if paper.authors:
        t.append(f"\n     {paper.authors}", style=_AUTHORS)
    tag = " · ".join(filter(None, [paper.venue, str(paper.year) if paper.year else None]))
    if tag:
        t.append(f"  [{tag}]", style=_TAG)
    return t


@app.command()
def search(
    title: str       = typer.Argument(..., help="Paper title (partial or full)"),
    output: str      = typer.Option(".", "-o", "--output", help="Output directory"),
    best: bool       = typer.Option(False, "--best", help="Download top result without prompting"),
    n: Optional[int] = typer.Option(None, "-n", help="Number of results to show (default: 5)"),
) -> None:
    limit = n or 5

    with console.status(f'Searching "{title}"', spinner="dots"):
        try:
            results = search_all(title, max_results=limit)
        except Exception as exc:
            err_console.print(f"[{_ERROR}]Error:[/{_ERROR}] {exc}")
            raise typer.Exit(1)

    if not results:
        err_console.print(f"[{_ERROR}]No results[/{_ERROR}]")
        raise typer.Exit(1)

    if best or len(results) == 1:
        paper = results[0]
    else:
        console.print()
        for i, p in enumerate(results, 1):
            row = Text(f" {i}  ", style=_INDEX)
            row.append_text(_format(p, title))
            console.print(row)
            console.print()
        idx_str = typer.prompt("Select", default="1")
        selected = _parse_selection(idx_str, len(results))
        if selected is None:
            err_console.print(f"[{_ERROR}]Invalid selection[/{_ERROR}]")
            raise typer.Exit(1)
        if len(selected) == 1:
            paper = results[selected[0]]
        else:
            # Multiple selected: download all, report each path
            for i in selected:
                p = results[i]
                with console.status(f"Downloading {p.title}...", spinner="dots"):
                    saved = download_pdf(p, output)
                if saved:
                    console.print(f"[{_PATH}]{saved}[/{_PATH}]")
                else:
                    err_console.print(f"[{_ERROR}]no pdf found:[/{_ERROR}] {p.title}")
            return

    with console.status("Downloading...", spinner="dots"):
        saved_path = download_pdf(paper, output)

    if saved_path:
        console.print(f"[{_PATH}]{saved_path}[/{_PATH}]")
    else:
        err_console.print(f"[{_ERROR}]No pdf found[/{_ERROR}]")
        if paper.doi:
            err_console.print(f"https://doi.org/{paper.doi}")
        sys.exit(1)


def main() -> None:
    app()

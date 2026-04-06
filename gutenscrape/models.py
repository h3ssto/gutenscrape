from dataclasses import dataclass
from typing import Optional


@dataclass
class Paper:
    title: str
    authors: str
    year: Optional[int]
    doi: Optional[str] = None
    arxiv_id: Optional[str] = None
    pdf_url: Optional[str] = None
    venue: Optional[str] = None
    source: str = ""

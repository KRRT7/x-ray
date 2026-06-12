"""
Find bad redactions.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import TypedDict

import requests
from core_pdf.document.document import PdfDocument


class RedactionType(TypedDict):
    bbox: tuple[float, ...]
    text: str


PdfRedactionsDict = dict[int, list[RedactionType]]


def _resolve_source(file: str | bytes | Path) -> str | bytes | Path:
    if isinstance(file, bytes):
        return file
    if isinstance(file, str) and file.startswith("https://"):
        response = requests.get(file, timeout=10)
        response.raise_for_status()
        return response.content
    return file


def _is_reportable(candidate: object) -> bool:
    return getattr(candidate, "class_name", None) == "bad_redaction" and getattr(candidate, "score", 0.0) >= 0.65


def inspect(file: str | bytes | Path) -> PdfRedactionsDict:
    pdf_source = _resolve_source(file)
    with PdfDocument(pdf_source) as pdf:
        bad_redactions: PdfRedactionsDict = {}
        for page_number, page in enumerate(pdf.pages, start=1):
            redactions = [
                {"bbox": candidate.bbox, "text": candidate.hidden_text}
                for candidate in page.get_redaction_analysis().candidates
                if _is_reportable(candidate)
            ]
            if redactions:
                bad_redactions[page_number] = redactions
    return bad_redactions


def cli(args: list[str] | None = None) -> None:
    if not args:
        args = sys.argv[1:]
    file = args[0]
    print(json.dumps(inspect(file), indent=2))


__all__ = ["inspect", "cli"]

"""Print a lightweight layout trace for a PDF using core-pdf.

The helper reports page sizes, text runs, and drawing rectangles.
"""

from __future__ import annotations

import sys
from pathlib import Path

from core_pdf.inspection import InspectionDocument as PdfDocument


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print("usage: layout-analyzer.py INPUT.pdf", file=sys.stderr)
        return 2

    pdf_path = Path(argv[1])
    with PdfDocument(pdf_path) as doc:
        print(f"file: {pdf_path}")
        for page in doc.pages:
            print(
                f"page {page.page_number}: size={page.width:g}x{page.height:g} "
                f"text_runs={len(page.chars)} drawings={len(page.get_drawings())}"
            )
            for drawing in page.get_drawings()[:10]:
                rect = drawing["rect"]
                if rect is None:
                    continue
                print(
                    f"  drawing seq={drawing['seqno']} fill={drawing['fill']} "
                    f"opacity={drawing['fill_opacity']} rect={tuple(rect)}"
                )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

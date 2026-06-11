"""
Utilities for working with PDFs and redactions.
"""

from __future__ import annotations

import re
import typing

from core_pdf.api.page import PdfPage
from core_pdf.layout.geometry import RectBox as Rect

from .custom_types import CharDictType, RedactionType
from .text_utils import is_ok_words, is_repeated_chars

YEAR_RE = re.compile(r"\b(?:19|20)\d{2}\b")
FILING_STAMP_RE = re.compile(r"(?i)filed.*\d{1,2}[/\-]\d{1,2}(?:[/\-]\d{1,4})?")
NUMERIC_FRAGMENT_RE = re.compile(r"^[\d\s:;,\-./()]+$")


def _is_dark_fill(fill: tuple[float, ...] | None) -> bool:
    if fill is None:
        return False
    rgb = fill[:3]
    return sum(rgb) <= 0.6


def _looks_like_filing_stamp(text: str) -> bool:
    return bool(FILING_STAMP_RE.search(text))


def _looks_like_paragraph(text: str) -> bool:
    words = text.split()
    return len(text) > 140 and len(words) > 20


def _looks_like_visible_prose(text: str) -> bool:
    words = text.split()
    return (
        len(words) > 1
        and bool(YEAR_RE.search(text))
        or (
            len(text) <= 15
            and len(words) >= 2
            and all(word.isalpha() and word.islower() for word in words)
            and all(len(word) <= 5 for word in words)
        )
    )


def _intersection_area(a: Rect, b: Rect) -> float:
    x0 = max(a.x0, b.x0)
    y0 = max(a.y0, b.y0)
    x1 = min(a.x1, b.x1)
    y1 = min(a.y1, b.y1)
    if x1 <= x0 or y1 <= y0:
        return 0.0
    return (x1 - x0) * (y1 - y0)


def get_good_rectangles(page: PdfPage) -> list[Rect]:
    """Find rectangles in the PDFs that might be redactions."""
    drawings = page.get_drawings()
    good_rectangles: list[Rect] = []
    for drawing in drawings:
        if drawing.get("fill_opacity") is None or drawing["fill_opacity"] != 1:
            # Not opaque. Probably a highlight or similar.
            continue
        if drawing["fill"] is None or not _is_dark_fill(drawing["fill"]):
            # Unfilled box (transparent to the eye, but distinct from ones that
            # have opacity of 0), or too light to be a redaction.
            continue
        if len(drawing.get("items", ())) != 1:
            continue

        rectangles = [item[1] for item in drawing["items"] if item[0] == "re"]
        for rectangle in rectangles:
            rectangle.seqno = drawing["seqno"]
            rectangle.fill = drawing["fill"]
            if rectangle.y1 <= 43:
                # It's a header, ignore it.
                continue
            if (
                # Eliminate horizontal lines.
                rectangle.height > 4
                # Eliminate vertical lines, like those along margins.
                and rectangle.width > 4
            ):
                if rectangle.is_infinite:
                    rectangle.normalize()
                good_rectangles.append(rectangle)
    return good_rectangles


def intersects(
    text_rect: Rect,
    rectangles: list[Rect],
    occlusion_threshold: float = 0.0,
) -> bool:
    """Determine if a rectangle intersects or is occluded by a list of others."""
    for rect in rectangles + [text_rect]:
        assert all([hasattr(rect, "seqno"), hasattr(rect, "fill")]), (
            "Rectangle lacks required 'seqno' or 'fill' attribute."
        )

    area_of_bbox = abs(text_rect.get_area())
    if area_of_bbox <= 0:
        return False

    greatest_occluded = 0.0
    for rect in rectangles:
        intersecting_area = _intersection_area(text_rect, rect)
        if intersecting_area <= 0:
            continue
        if rect.seqno > text_rect.seqno:
            # Intersecting text was drawn first, meaning it's behind the rect.
            greatest_occluded = max(greatest_occluded, intersecting_area)
        elif rect.fill == text_rect.fill:
            # Intersecting and same color. This makes text invisible even if
            # it's drawn on top of the rect.
            greatest_occluded = max(greatest_occluded, intersecting_area)

    if greatest_occluded <= 0:
        return False
    percent_occluded = greatest_occluded / area_of_bbox
    return percent_occluded > occlusion_threshold


def get_intersecting_chars(page: PdfPage, rectangles: list[Rect]) -> list[CharDictType]:
    """Get the chars that are occluded by the rectangles."""
    if len(rectangles) == 0:
        return []

    spans = page.get_texttrace()
    intersecting_chars: list[CharDictType] = []
    for span in spans:
        span_seq_no = span["seqno"]
        span_color = span["color"]
        span_rect = span["bbox"]
        span_rect.seqno = span_seq_no
        span_rect.fill = span_color
        span_is_hidden = False
        for rect in rectangles:
            if _intersection_area(span_rect, rect) <= 0:
                continue
            if rect.seqno > span_seq_no or rect.fill == span_color:
                span_is_hidden = True
                break
        if not span_is_hidden:
            continue

        for char in span["chars"]:
            char_rect = char[3]
            char_rect.seqno = span_seq_no
            char_rect.fill = span_color
            char_dict: CharDictType = {
                "rect": char_rect,
                "c": chr(char[0]),
            }
            intersecting_chars.append(char_dict)

    return intersecting_chars


def group_chars_by_rect(
    chars: list[CharDictType],
    rectangles: list[Rect],
) -> list[RedactionType]:
    """Group intersecting chars back into words and associate them with rectangles."""
    redactions: list[RedactionType] = []
    seq_sorted_rects = sorted(rectangles, key=lambda x: x.seqno, reverse=True)
    for rect in seq_sorted_rects:
        redactions.append({"bbox": (rect.x0, rect.y0, rect.x1, rect.y1), "text": ""})

    for char in chars:
        for redaction, rect in zip(redactions, seq_sorted_rects, strict=True):
            if _intersection_area(char["rect"], rect) > 0:
                redaction["text"] += char["c"]
                break

    return redactions


@typing.no_type_check  # It gets confused w/filters
def filter_redactions_by_text(
    redactions: list[RedactionType],
) -> list[RedactionType]:
    """Filter out redactions that are not actually bad."""
    # Isn't just repeated text like XXXX
    redactions = filter(lambda r: not is_repeated_chars(r["text"]), redactions)
    # Has non-whitespace content and isn't blank
    redactions = filter(lambda r: r["text"].strip(), redactions)
    # Has some letters or numbers (isn't just a rectangle with nothing under it)
    redactions = filter(lambda r: re.search(r"[\d\w]", r["text"]), redactions)
    # Has OK words in redaction
    redactions = filter(lambda r: is_ok_words(r["text"]), redactions)
    redactions = filter(lambda r: not _looks_like_filing_stamp(r["text"]), redactions)
    redactions = filter(lambda r: not NUMERIC_FRAGMENT_RE.fullmatch(r["text"].strip()), redactions)
    redactions = filter(lambda r: not _looks_like_paragraph(r["text"]), redactions)
    redactions = filter(lambda r: not _looks_like_visible_prose(r["text"]), redactions)
    return list(redactions)


def filter_redactions_by_pixmap(
    redactions: list[RedactionType],
    page: PdfPage,
) -> list[RedactionType]:
    """Pure-Python approximation of the old pixmap filter.

    We keep the function name to preserve the pipeline shape, but the actual
    filtering now relies on the geometry and trace data already captured by
    core-pdf.
    """
    bad_redactions = []
    spans = page.get_texttrace()
    for redaction in redactions:
        bbox = Rect(*redaction["bbox"])
        has_inconsistent_layers = False

        for span in spans:
            span_rect = span["bbox"]
            span_rect.seqno = span["seqno"]
            span_rect.fill = span["color"]
            if _intersection_area(span_rect, bbox) <= 0:
                continue
            if span["color"] is not None and span["color"] != (0.0, 0.0, 0.0):
                has_inconsistent_layers = True
                break

        if has_inconsistent_layers:
            continue
        bad_redactions.append(redaction)

    return bad_redactions


def get_bad_redactions(page: PdfPage) -> list[RedactionType]:
    """Get the bad redactions for a page from a PDF."""
    good_rectangles = get_good_rectangles(page)
    intersecting_chars = get_intersecting_chars(page, good_rectangles)
    redactions = group_chars_by_rect(intersecting_chars, good_rectangles)
    bad_redactions = filter_redactions_by_text(redactions)
    bad_redactions = filter_redactions_by_pixmap(bad_redactions, page)
    return bad_redactions

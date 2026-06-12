"""
X-Ray Tests
"""

from pathlib import Path
from unittest import TestCase

import xray

root_path = Path(__file__).resolve().parent / "assets"


class InspectApiTest(TestCase):
    """Does the inspect API work properly?"""

    def test_inspect_works_with_path_or_str(self):
        path_str = "rectangles_yes.pdf"
        paths = (
            root_path / path_str,
            str(root_path / path_str),
        )
        for path in paths:
            redactions = xray.inspect(path)
            self.assertIsInstance(redactions, dict)

    def test_inspect_works_with_bytes(self):
        path = root_path / "rectangles_yes.pdf"
        with open(path, "rb") as f:
            data = f.read()

        redactions = xray.inspect(data)
        self.assertIsInstance(redactions, dict)

    def test_inspect_returns_document_map(self):
        redactions = xray.inspect(root_path / "rectangles_yes.pdf")
        self.assertIsInstance(redactions, dict)
        # Page numbers are 1-indexed, integers
        for k in redactions:
            self.assertIsInstance(k, int)
            self.assertGreaterEqual(k, 1)
            # Each entry is a list of dicts with bbox and text
            for item in redactions[k]:
                self.assertIn("bbox", item)
                self.assertIn("text", item)

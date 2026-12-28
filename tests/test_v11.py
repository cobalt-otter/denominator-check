"""Resource bound and Markdown format tests."""

import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from dencheck.__main__ import main
from dencheck.core import CSV_LIMIT, INCLUDE_LIMIT, InputError, ROW_LIMIT, compare

ROOT = Path(__file__).resolve().parents[1]


class LimitsAndMarkdownTests(unittest.TestCase):
    def run_main(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(argv)
        return code, out.getvalue(), err.getvalue()

    def simple_case(self, root):
        before = root / "b.csv"
        after = root / "a.csv"
        contract = root / "c.json"
        before.write_text("g,n,d\nA,1,2\n", encoding="utf-8")
        after.write_text("g,n,d\nA,1,2\n", encoding="utf-8")
        contract.write_text(json.dumps({
            "version": 1, "metric": "R|ate <x> [link]",
            "before": {"population": "P", "group": "g", "numerator": "n",
                       "denominator": "d", "include": ["A"], "places": 2},
            "after": {"population": "P", "group": "g", "numerator": "n",
                      "denominator": "d", "include": ["A"], "places": 2},
        }), encoding="utf-8")
        return before, after, contract

    def test_markdown_escapes_table_cells_and_preserves_exit(self):
        with tempfile.TemporaryDirectory() as tmp:
            b, a, c = self.simple_case(Path(tmp))
            code, out, err = self.run_main([str(b), str(a), "--contract", str(c), "--format", "markdown"])
            self.assertEqual(code, 0, err)
            self.assertIn("## Denominator Check · OK", out)
            self.assertIn("R&#124;ate &lt;x&gt;", out)
            self.assertNotIn("R|ate <x>", out)

            html_path = Path(tmp) / "report.html"
            code2, out2, _ = self.run_main(
                [str(b), str(a), "--contract", str(c), "--format", "markdown", "--html", str(html_path)]
            )
            self.assertEqual(code2, 0, code2)
            self.assertEqual(out, out2)
            self.assertTrue(html_path.is_file())

            demo_code, demo_out, _ = self.run_main(["--demo", "--format", "markdown"])
            self.assertEqual(demo_code, 1)
            self.assertIn("REVIEW", demo_out)

    def test_include_row_and_byte_limits_reject_excess(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            b, a, c = self.simple_case(root)
            with patch("dencheck.core.INCLUDE_LIMIT", 0):
                with self.assertRaises(InputError):
                    compare(b, a, c)
            with patch("dencheck.core.ROW_LIMIT", 0):
                with self.assertRaises(InputError):
                    compare(b, a, c)
            with patch("dencheck.core.CSV_LIMIT", 4):
                with self.assertRaises(InputError):
                    compare(b, a, c)

    def test_defaults_are_documented_constants(self):
        self.assertEqual(CSV_LIMIT, 64 * 1024 * 1024)
        self.assertEqual(INCLUDE_LIMIT, 50_000)
        self.assertEqual(ROW_LIMIT, 200_000)

    def test_nonregular_input_is_rejected(self):
        if not hasattr(os, "mkfifo"):
            self.skipTest("FIFO unsupported")
        with tempfile.TemporaryDirectory() as tmp:
            fifo = Path(tmp) / "pipe.csv"
            os.mkfifo(fifo)
            _, _, c = self.simple_case(Path(tmp))
            with self.assertRaises(InputError):
                compare(fifo, fifo, c)


if __name__ == "__main__":
    unittest.main()

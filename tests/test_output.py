"""Exercise a complete, exclusive handoff of a report to its final name."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from dencheck.output import write_report


class OutputTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="dencheck report ")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.path = self.root / "两版 report.html"

    @unittest.skipUnless(os.name == "posix", "requires POSIX file-size limits")
    def test_real_cli_retries_after_a_short_write(self):
        # Limit only this subprocess. A report exceeds 1 KiB on both editions.
        bootstrap = """
import resource, runpy, signal
signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
resource.setrlimit(resource.RLIMIT_FSIZE, (1024, 1024))
runpy.run_module("dencheck", run_name="__main__")
"""
        root = Path(__file__).resolve().parents[1]
        args = ["examples/before.csv", "examples/after.csv", "--contract",
                "examples/contract.json", "--html", self.path]
        proc = subprocess.run([sys.executable, "-B", "-c", bootstrap, *args], cwd=root,
                              capture_output=True, timeout=15)
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertNotIn(b"Traceback", proc.stderr)
        self.assertEqual(list(self.root.iterdir()), [])
        proc = subprocess.run([sys.executable, "-B", "-m", "dencheck", *args], cwd=root,
                              capture_output=True, timeout=15)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(self.path.read_text(encoding="utf-8").strip().endswith("</html>"))

    def test_encoding_failure_does_not_leave_an_empty_report(self):
        with self.assertRaises(UnicodeEncodeError):
            write_report(self.path, "unfinished\ud800")
        self.assertEqual(list(self.root.iterdir()), [])

    def test_interrupted_flush_does_not_publish_a_report(self):
        for failure in (KeyboardInterrupt(), OSError("storage unavailable")):
            with self.subTest(failure=type(failure)), patch("os.fsync", side_effect=failure):
                with self.assertRaises(type(failure)):
                    write_report(self.path, "report data")
                self.assertEqual(list(self.root.iterdir()), [])
        write_report(self.path, "retried ✓")
        self.assertEqual(self.path.read_text(encoding="utf-8"), "retried ✓")
        self.assertEqual(list(self.root.iterdir()), [self.path])

    def test_a_file_created_while_writing_wins(self):
        def concurrent_save(_):
            self.assertFalse(self.path.exists())
            self.path.write_text("other report", encoding="utf-8")

        with patch("os.fsync", side_effect=concurrent_save):
            with self.assertRaises(FileExistsError):
                write_report(self.path, "my report")
        self.assertEqual(self.path.read_text(encoding="utf-8"), "other report")
        self.assertEqual(list(self.root.iterdir()), [self.path])

    def test_publication_failure_removes_the_temporary_file(self):
        publish = "os.rename" if os.name == "nt" else "os.link"
        with patch(publish, side_effect=PermissionError("read only")):
            with self.assertRaises(PermissionError):
                write_report(self.path, "data")
        self.assertEqual(list(self.root.iterdir()), [])


if __name__ == "__main__":
    unittest.main()

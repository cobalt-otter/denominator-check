"""Exercise the first run, argument diagnostics and bundled comparison."""

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from dencheck import __version__
from dencheck.__main__ import main

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
FILES = (EXAMPLES / "before.csv", EXAMPLES / "after.csv", "--contract", EXAMPLES / "scope.json")
COMMAND = ("py -3" if os.name == "nt" else "python3") + " -m dencheck"


class EntryTests(unittest.TestCase):
    def cli(self, expected, *args, cwd=ROOT):
        proc = subprocess.run(
            [sys.executable, "-B", "-m", "dencheck", *args], cwd=cwd,
            env={**os.environ, "PYTHONPATH": str(ROOT)}, capture_output=True,
            encoding="utf-8", timeout=15,
        )
        self.assertEqual(proc.returncode, expected, proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        if expected == 2:
            self.assertFalse(proc.stdout)
            return proc.stderr
        self.assertFalse(proc.stderr)
        return proc.stdout

    def test_empty_command_offers_copyable_demo_on_stderr(self):
        for args, suffix, status in [((), "", "REVIEW"), (("--lang", "zh"), " --lang zh", "需复核")]:
            with self.subTest(args=args):
                tip = self.cli(2, *args)
                self.assertIn(COMMAND + " --demo" + suffix, tip)
                self.assertIn(status, tip)
                self.assertIn("1", tip)
                self.assertIn("--help", tip)
                self.assertLessEqual(len(tip.splitlines()), 7)

    def test_help_and_version_in_either_option_order(self):
        self.assertIn("--demo", self.cli(0, "--help"))
        for args in [("--lang", "zh", "--help"), ("-h", "--lang=zh")]:
            with self.subTest(args=args):
                help_text = self.cli(0, *args)
                for word in ("用法", "--demo", "--contract", "分母", "需复核", "退出码"):
                    self.assertIn(word, help_text)
                self.assertNotIn("show this help", help_text)
        self.assertEqual(self.cli(0, "--lang", "zh", "--version").strip(),
                         f"dencheck {__version__}")

    def test_demo_uses_package_examples_from_another_directory(self):
        reference = self.cli(1, FILES[0], "--format", "json", *FILES[1:])
        with tempfile.TemporaryDirectory() as directory:
            report = Path(directory) / "复核.html"
            demo = self.cli(1, "--demo", "--lang", "zh", "--format", "json",
                            "--html", report.name, cwd=directory)
            self.assertEqual(json.loads(demo), json.loads(reference))
            self.assertIn('lang="zh-CN"', report.read_text(encoding="utf-8"))
            self.assertEqual(list(Path(directory).iterdir()), [report])

    def test_demo_text_explains_the_review_exit(self):
        self.assertIn("exit 1", self.cli(1, "--demo"))
        text = self.cli(1, "--lang=zh", "--demo")
        for word in ("需复核", "退出码 1", "-12.700000"):
            self.assertIn(word, text)

    def test_demo_never_silently_ignores_input_paths(self):
        for args in [(FILES[0],), FILES[2:], FILES]:
            with self.subTest(args=args):
                error = self.cli(2, "--demo", *args, "--lang", "zh")
                self.assertIn("--demo", error)
                self.assertIn("--contract", error)
                self.assertIn("不能", error)
                self.assertNotIn(str(ROOT), error)

    def test_usage_errors_identify_what_to_fix_in_chinese(self):
        for args, hint in [
            ((FILES[0],), "--contract"), (FILES[:2], "--contract"),
            (("--demo", "--format", "PRIVATE"), "json"),
            (("--demo", "--html"), "--html"), (("--unknown", "PRIVATE"), "--help"),
        ]:
            with self.subTest(args=args):
                error = self.cli(2, *args, "--lang", "zh")
                self.assertIn(hint, error)
                self.assertRegex(error, "[一-鿿]")
                self.assertNotIn("PRIVATE", error)

    def test_chinese_input_and_report_errors_are_private_and_actionable(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            missing = self.cli(2, root / "private.csv", *FILES[1:], "--lang", "zh")
            self.assertRegex(missing, "[一-鿿]")
            self.assertNotIn(directory, missing)
            existing = root / "existing.html"
            existing.write_bytes(b"unchanged")
            for target, hint in [(existing, "已存在"), (root / "absent" / "a.htm", "目录"),
                                 (root / "a.txt", ".html")]:
                with self.subTest(target=target):
                    error = self.cli(2, *FILES, "--lang", "zh", "--html", target)
                    self.assertIn(hint, error)
                    self.assertRegex(error, "[一-鿿]")
                    self.assertNotIn(directory, error)
            self.assertEqual(existing.read_bytes(), b"unchanged")
            self.assertEqual(list(root.iterdir()), [existing])

    def test_interrupt_returns_130_without_a_success_claim(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err), \
                patch("dencheck.__main__.compare", side_effect=KeyboardInterrupt):
            try:
                code = main([*map(str, FILES), "--lang", "zh"])
            except KeyboardInterrupt:
                self.fail("CLI let an interrupt escape")
        self.assertEqual(code, 130)
        self.assertFalse(out.getvalue())
        self.assertIn("中断", err.getvalue())
        self.assertIn("检查", err.getvalue())


if __name__ == "__main__":
    unittest.main()

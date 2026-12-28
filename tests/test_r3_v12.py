"""Tests for Round 3 --json-out and --max-delta-pp."""

import csv
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from fractions import Fraction
from unittest.mock import patch

from dencheck.__main__ import main
from dencheck.core import compare
from dencheck.output import write_json


ROOT = Path(__file__).resolve().parents[1]


class Round3Tests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="dencheck-r3-private-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.before = self.root / "before.csv"
        self.after = self.root / "after.csv"
        self.contract = self.root / "contract.json"
        # Before: 500/2500 = 20%; after: 628/2500 = 25.12%; raw delta = 5.12 pp.
        self.before.write_text("g,n,d\nA,500,2500\n", encoding="utf-8")
        self.after.write_text("g,n,d\nA,628,2500\n", encoding="utf-8")
        side = dict(group="g", numerator="n", denominator="d",
                    population="scheduled", include=["A"], places=2)
        self.spec = dict(version=1, metric="准时率 café",
                         before=dict(side), after=dict(side))
        self.save_contract()

    def save_contract(self):
        self.contract.write_text(json.dumps(self.spec, ensure_ascii=False),
                                 encoding="utf-8")

    def fixture_args(self):
        return [self.before, self.after, "--contract", self.contract]

    def run_cli(self, extra=(), before=None, after=None, contract=None):
        argv = [
            str(before if before is not None else self.before),
            str(after if after is not None else self.after),
            "--contract",
            str(contract if contract is not None else self.contract),
            *[str(item) for item in extra],
        ]
        proc = subprocess.run(
            [sys.executable, "-B", "-m", "dencheck", *argv],
            cwd=ROOT, env={**os.environ, "PYTHONPATH": str(ROOT)},
            capture_output=True, encoding="utf-8", timeout=15,
        )
        self.assertNotIn("Traceback", proc.stderr)
        return proc

    def run_main(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main([str(item) for item in argv])
        return code, out.getvalue(), err.getvalue()

    def assert_private_exit2(self, proc):
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertEqual(proc.stdout, "")
        self.assertNotIn(str(self.root), proc.stderr)
        self.assertNotIn(self.root.name, proc.stderr)

    def assert_main_private(self, code, out, err, expected_code=2):
        self.assertEqual(code, expected_code, err)
        if expected_code == 2:
            self.assertEqual(out, "")
        self.assertNotIn(str(self.root), err)
        self.assertNotIn(self.root.name, err)

    def test_json_out_equals_stdout_json_and_preserves_default_text(self):
        plain_text = self.run_cli()
        plain_json = self.run_cli(["--format", "json"])
        self.assertEqual(plain_text.returncode, 0, plain_text.stderr)
        self.assertEqual(plain_json.returncode, 0, plain_json.stderr)

        target = self.root / "结果 数据.json"
        proc = self.run_cli(["--format", "json", "--json-out", target])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stderr, "")
        self.assertEqual(proc.stdout, plain_json.stdout)
        loaded_file = json.loads(target.read_text(encoding="utf-8"))
        self.assertEqual(loaded_file, json.loads(plain_json.stdout))
        self.assertEqual(loaded_file, compare(self.before, self.after, self.contract))
        self.assertEqual(
            target.read_text(encoding="utf-8"),
            json.dumps(json.loads(plain_json.stdout), ensure_ascii=False, indent=2) + "\n",
        )
        self.assertIn("准时率 café", target.read_text(encoding="utf-8"))

        second = self.root / "second.json"
        combined_text = self.run_cli(["--json-out", second])
        self.assertEqual(combined_text.returncode, plain_text.returncode)
        self.assertEqual(combined_text.stdout, plain_text.stdout)
        self.assertEqual(combined_text.stderr, "")

    def test_json_out_review_exit_unchanged_and_file_still_written(self):
        self.spec["after"]["population"] = "all scheduled parcels"
        self.save_contract()
        baseline = self.run_cli(["--format", "json"])
        target = self.root / "review.json"
        proc = self.run_cli(["--format", "json", "--json-out", target])
        self.assertEqual(baseline.returncode, 1, baseline.stderr)
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertEqual(proc.stdout, baseline.stdout)
        self.assertEqual(proc.stderr, "")
        saved = json.loads(target.read_text(encoding="utf-8"))
        self.assertEqual(saved["status"], "review")
        self.assertEqual(saved["flags"], ["population_changed"])

    def test_json_out_accepts_uppercase_suffix_and_rejects_wrong_suffix(self):
        upper = self.root / "OUT.JSON"
        self.assertEqual(self.run_cli(["--json-out", upper]).returncode, 0)
        self.assertTrue(upper.is_file())
        for name in ("out.txt", "out", "out.csv", "out.html.json.txt"):
            dest = self.root / name
            proc = self.run_cli(["--json-out", dest])
            self.assert_private_exit2(proc)
            self.assertIn(".json", proc.stderr)
            self.assertFalse(dest.exists())

    def test_json_out_rejects_existing_file_and_missing_parent(self):
        existing = self.root / "existing.json"
        existing.write_text("private keep", encoding="utf-8")
        self.assert_private_exit2(self.run_cli(["--json-out", existing]))
        self.assertEqual(existing.read_text(encoding="utf-8"), "private keep")

        missing = self.root / "no-such-dir" / "out.json"
        self.assert_private_exit2(self.run_cli(["--json-out", missing]))
        self.assertFalse(missing.parent.exists())
        self.assertFalse(list(self.root.glob(".dencheck-*")))

    def test_json_out_rejects_dangling_and_live_symlink(self):
        dangling_target = self.root / "absent-target"
        dangling = self.root / "dangling.json"
        try:
            dangling.symlink_to(dangling_target)
        except (OSError, NotImplementedError):
            self.skipTest("symlink creation unavailable")
        self.assert_private_exit2(self.run_cli(["--json-out", dangling]))
        self.assertTrue(dangling.is_symlink())
        self.assertFalse(dangling_target.exists())

        victim = self.root / "victim.txt"
        victim.write_text("unchanged", encoding="utf-8")
        live = self.root / "live.json"
        live.symlink_to(victim)
        self.assert_private_exit2(self.run_cli(["--json-out", live]))
        self.assertTrue(live.is_symlink())
        self.assertEqual(victim.read_text(encoding="utf-8"), "unchanged")

    def test_three_target_preflight_any_failure_leaves_zero_new_files(self):
        for mode in ("json-suffix", "json-exists", "csv-suffix", "csv-exists",
                     "html-suffix", "html-exists", "json-parent", "csv-parent"):
            with self.subTest(mode=mode):
                work = self.root / ("work-" + mode)
                work.mkdir()
                csv_out = work / "groups.csv"
                json_out = work / "result.json"
                html_out = work / "report.html"
                if mode == "json-suffix":
                    json_out = work / "result.txt"
                elif mode == "json-exists":
                    json_out.write_text("keep json", encoding="utf-8")
                elif mode == "csv-suffix":
                    csv_out = work / "groups.txt"
                elif mode == "csv-exists":
                    csv_out.write_text("keep csv", encoding="utf-8")
                elif mode == "html-suffix":
                    html_out = work / "report.txt"
                elif mode == "html-exists":
                    html_out.write_text("keep html", encoding="utf-8")
                elif mode == "json-parent":
                    json_out = work / "missing-sub" / "result.json"
                elif mode == "csv-parent":
                    csv_out = work / "missing-sub" / "groups.csv"

                before_entries = sorted(p.name for p in work.iterdir())
                before_bytes = {p.name: p.read_bytes() for p in work.iterdir()}
                proc = self.run_cli([
                    "--groups-csv", csv_out, "--json-out", json_out, "--html", html_out,
                ])
                self.assert_private_exit2(proc)
                self.assertEqual(sorted(p.name for p in work.iterdir()), before_entries)
                self.assertEqual({p.name: p.read_bytes() for p in work.iterdir()}, before_bytes)
                self.assertFalse(list(work.glob(".dencheck-*")))

    def test_all_three_targets_written_and_default_stdout_unchanged(self):
        plain = self.run_cli()
        csv_out = self.root / "groups.csv"
        json_out = self.root / "result.json"
        html_out = self.root / "report.html"
        proc = self.run_cli([
            "--groups-csv", csv_out, "--json-out", json_out, "--html", html_out,
        ])
        self.assertEqual(proc.returncode, plain.returncode)
        self.assertEqual(proc.stdout, plain.stdout)
        self.assertEqual(proc.stderr, "")
        self.assertEqual(json.loads(json_out.read_text(encoding="utf-8")),
                         compare(self.before, self.after, self.contract))
        with csv_out.open("r", encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.reader(stream))
        self.assertEqual(rows[0], ["group", "kind", "before_n", "before_d",
                                   "after_n", "after_d", "effect"])
        self.assertEqual(len(rows), 2)
        self.assertTrue(html_out.read_text(encoding="utf-8").startswith("<!doctype html>"))

    def test_real_write_failure_on_second_target_rolls_back_first(self):
        csv_out = self.root / "groups.csv"
        json_out = self.root / "result.json"
        html_out = self.root / "report.html"
        keep = self.root / "keep.txt"
        keep.write_text("do not touch", encoding="utf-8")
        before_names = sorted(p.name for p in self.root.iterdir())

        real_fsync = os.fsync
        calls = []

        def flaky_fsync(fd):
            calls.append(fd)
            if len(calls) == 2:
                raise OSError("simulated full disk with secret path")
            return real_fsync(fd)

        with patch("os.fsync", side_effect=flaky_fsync):
            code, out, err = self.run_main(self.fixture_args() + [
                "--groups-csv", csv_out, "--json-out", json_out, "--html", html_out,
            ])
        self.assertEqual(len(calls), 2)
        self.assert_main_private(code, out, err)
        self.assertNotIn("secret path", err)
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), before_names)
        self.assertEqual(keep.read_text(encoding="utf-8"), "do not touch")
        self.assertFalse(csv_out.exists() or json_out.exists() or html_out.exists())

    def test_inode_guard_never_unlinks_replaced_earlier_target(self):
        csv_out = self.root / "groups.csv"
        json_out = self.root / "result.json"
        html_out = self.root / "report.html"
        replacement = self.root / "replacement-source.tmp"

        def replace_then_fail(destination, html_text):
            self.assertTrue(csv_out.exists())
            self.assertTrue(json_out.exists())
            replacement.write_text("competitor replacement", encoding="utf-8")
            os.replace(replacement, csv_out)  # different inode at the same path
            raise OSError("simulated later write failure")

        with patch("dencheck.__main__.write_report", side_effect=replace_then_fail):
            code, out, err = self.run_main(self.fixture_args() + [
                "--groups-csv", csv_out, "--json-out", json_out, "--html", html_out,
            ])
        self.assert_main_private(code, out, err)
        # Replaced file has a different inode: rollback must NOT delete it.
        self.assertTrue(csv_out.exists())
        self.assertEqual(csv_out.read_text(encoding="utf-8"), "competitor replacement")
        # Unchanged file published by us is rolled back; failed target never appears.
        self.assertFalse(json_out.exists())
        self.assertFalse(html_out.exists())
        self.assertFalse(replacement.exists())
        self.assertFalse(list(self.root.glob(".dencheck-*")))

    def test_concurrent_claim_after_preflight_preserves_winner_and_rolls_back_own(self):
        csv_out = self.root / "groups.csv"
        json_out = self.root / "claimed.json"

        def claim_json_name(_):
            json_out.write_text("other writer won", encoding="utf-8")

        with patch("os.fsync", side_effect=claim_json_name):
            code, out, err = self.run_main(self.fixture_args() + [
                "--groups-csv", csv_out, "--json-out", json_out,
            ])
        self.assert_main_private(code, out, err)
        self.assertEqual(json_out.read_text(encoding="utf-8"), "other writer won")
        self.assertFalse(csv_out.exists())
        self.assertFalse(list(self.root.glob(".dencheck-*")))

    def test_max_delta_pp_exact_boundary_and_slight_excess(self):
        baseline = self.run_cli()
        self.assertEqual(Fraction(compare(self.before, self.after, self.contract)["delta"]["raw"]),
                         Fraction("5.12"))
        for text, expected in (("5.12", 0), ("5.13", 0), ("5.11", 1), ("0", 1), ("0.0", 1)):
            with self.subTest(text=text):
                proc = self.run_cli(["--max-delta-pp", text])
                self.assertEqual(proc.returncode, expected, proc.stderr)
                self.assertEqual(proc.stderr, "")
                self.assertEqual(proc.stdout, baseline.stdout)

    def test_max_delta_pp_uses_absolute_raw_delta_and_review_stays_1(self):
        # Swap editions: raw delta becomes -5.12; threshold compares abs(raw).
        neg_exact = self.run_cli(["--max-delta-pp", "5.12"],
                                 before=self.after, after=self.before)
        neg_over = self.run_cli(["--max-delta-pp", "5.11"],
                                before=self.after, after=self.before)
        self.assertEqual(neg_exact.returncode, 0, neg_exact.stderr)
        self.assertEqual(neg_over.returncode, 1, neg_over.stderr)

        # Unchanged rate passes threshold 0.
        zero = self.run_cli(["--max-delta-pp", "0"], before=self.before, after=self.before)
        self.assertEqual(zero.returncode, 0, zero.stderr)

        # Review status remains exit 1 even with a generous delta threshold.
        self.spec["after"]["population"] = "changed population"
        self.save_contract()
        review = self.run_cli(["--max-delta-pp", "1000"])
        self.assertEqual(review.returncode, 1, review.stderr)
        self.assertEqual(review.stderr, "")

    def test_max_delta_pp_exit_2_priority_and_files_written_on_gate_exit_1(self):
        bad_after = self.root / "bad-after.csv"
        bad_after.write_text("g,n,d\nA,9000,1\n", encoding="utf-8")
        target = self.root / "never.json"
        proc = self.run_cli(["--max-delta-pp", "0.01", "--json-out", target], after=bad_after)
        self.assert_private_exit2(proc)
        self.assertFalse(target.exists())

        # Threshold exit 1 behaves like review exit 1: requested files still publish.
        ok_target = self.root / "published-on-gate.json"
        over = self.run_cli(["--max-delta-pp", "5.11", "--json-out", ok_target])
        self.assertEqual(over.returncode, 1, over.stderr)
        self.assertEqual(over.stderr, "")
        self.assertTrue(ok_target.is_file())

    def test_invalid_max_delta_pp_strings_exit_2_without_echo_or_files(self):
        bad_values = ("", "-1", "+1", "-0.1", ".5", "1.", "1.234", "1e1", "1E1",
                      "1/2", "NaN", "inf", "-inf", " 1", "1 ", "1,5")
        for index, value in enumerate(bad_values):
            with self.subTest(value=value):
                target = self.root / f"bad-{index}.json"
                proc = self.run_cli(["--max-delta-pp", value, "--json-out", target])
                self.assert_private_exit2(proc)
                self.assertFalse(target.exists())

    def test_missing_option_values_and_double_dash_handling(self):
        code, out, err = self.run_main(self.fixture_args() + ["--json-out"])
        self.assert_main_private(code, out, err)
        code, out, err = self.run_main(self.fixture_args() + ["--max-delta-pp"])
        self.assert_main_private(code, out, err)
        code, out, err = self.run_main(self.fixture_args() + [
            "--json-out", self.root / "PRIVATE-missing-value.json", "--max-delta-pp",
        ])
        self.assert_main_private(code, out, err)
        self.assertFalse((self.root / "PRIVATE-missing-value.json").exists())

        # Before --: two files + contract are complete. After --: extra tokens are files.
        code, out, err = self.run_main([
            "--contract", self.contract, "--", self.before, self.after,
        ])
        self.assert_main_private(code, out, err, expected_code=0)
        target = self.root / "after-double-dash.json"
        code, out, err = self.run_main([
            "--contract", self.contract, "--", self.before, self.after,
            "--json-out", target,
        ])
        self.assert_main_private(code, out, err, expected_code=2)
        self.assertFalse(target.exists())

    def test_print_schema_conflicts_and_new_options_do_not_change_schema_alone(self):
        target = self.root / "schema-conflict.json"
        for extra in (["--json-out", target], ["--max-delta-pp", "1"]):
            with self.subTest(extra=extra):
                proc = subprocess.run(
                    [sys.executable, "-B", "-m", "dencheck", "--print-schema",
                     *[str(x) for x in extra]],
                    cwd=ROOT, env={**os.environ, "PYTHONPATH": str(ROOT)},
                    capture_output=True, encoding="utf-8", timeout=15,
                )
                self.assertEqual(proc.returncode, 2)
                self.assertEqual(proc.stdout, "")
                self.assertFalse(target.exists())
        alone = subprocess.run(
            [sys.executable, "-B", "-m", "dencheck", "--print-schema"],
            cwd=ROOT, capture_output=True, encoding="utf-8", timeout=15,
        )
        self.assertEqual(alone.returncode, 0, alone.stderr)
        self.assertEqual(json.loads(alone.stdout)["$schema"],
                         "https://json-schema.org/draft/2020-12/schema")

    def test_direct_write_json_exclusivity_suffix_and_failure_cleanup(self):
        target = self.root / "direct.json"
        payload = {"text": "东", "nested": {"a": 1}, "flag": False}
        self.assertIsNone(write_json(target, payload))
        raw = target.read_bytes()
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
        self.assertIn("东", raw.decode("utf-8"))
        self.assertEqual(json.loads(raw.decode("utf-8")), payload)
        with self.assertRaises(FileExistsError):
            write_json(target, {"different": True})
        self.assertEqual(json.loads(target.read_text(encoding="utf-8")), payload)

        bad_suffix = self.root / "direct.txt"
        with self.assertRaises(ValueError):
            write_json(bad_suffix, payload)
        fresh = self.root / "fresh.json"
        with patch("os.fsync", side_effect=OSError("storage full")):
            with self.assertRaises(OSError):
                write_json(fresh, payload)
        self.assertFalse(fresh.exists())
        self.assertFalse(list(self.root.glob(".dencheck-*")))

    def test_keyboard_interrupt_during_later_write_rolls_back_and_returns_130(self):
        csv_out = self.root / "groups.csv"
        json_out = self.root / "interrupt.json"
        with patch("dencheck.__main__.write_json", side_effect=KeyboardInterrupt):
            code, out, err = self.run_main(self.fixture_args() + [
                "--groups-csv", csv_out, "--json-out", json_out,
            ])
        self.assertEqual(code, 130)
        self.assertEqual(out, "")
        self.assertNotIn(str(self.root), err)
        self.assertFalse(csv_out.exists())
        self.assertFalse(json_out.exists())
        self.assertFalse(list(self.root.glob(".dencheck-*")))

    def test_invalid_input_and_unknown_flags_never_leak_paths(self):
        # Sanity check that errors from CLI wrapper do not contain root or basename.
        secret_named = self.root / ("PRIVATE-" + self.root.name + ".csv")
        proc = self.run_cli(["--json-out", self.root / "never.json"], after=secret_named)
        self.assert_private_exit2(proc)
        proc2 = self.run_cli(["--unknown-option", str(self.root / "SECRET")])
        self.assert_private_exit2(proc2)
        self.assertNotIn("SECRET", proc2.stderr)
        self.assertFalse((self.root / "never.json").exists())


if __name__ == "__main__":
    unittest.main()
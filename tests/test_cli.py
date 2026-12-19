"""Exercise the actual module entry point, including filesystem behavior."""

import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from fractions import Fraction
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"


class ReportReader(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = set()
        self.attrs = set()
        self.words = []

    def handle_starttag(self, tag, attrs):
        self.tags.add(tag)
        self.attrs.update(k for k, _ in attrs)

    def handle_data(self, value):
        self.words.append(value)


class CommandTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="dencheck 空间 ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.report = self.root / "report 复核.html"

    def cli(self, expected, contract="contract", before="before", after="after",
            options=()):
        def path(value, extension):
            if isinstance(value, Path):
                return value
            return EXAMPLES / (value + extension)

        command = [sys.executable, "-B", "-m", "dencheck",
                   path(before, ".csv"), path(after, ".csv"),
                   "--contract", path(contract, ".json"), *options]
        proc = subprocess.run(command, cwd=ROOT, capture_output=True,
                              encoding="utf-8", timeout=15)
        self.assertEqual(proc.returncode, expected, proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        if expected == 2:
            self.assertNotIn(str(self.root), proc.stderr)
            self.assertFalse(proc.stdout)
            return proc.stderr
        self.assertFalse(proc.stderr)
        return proc.stdout

    def json_result(self, expected=0, **kwargs):
        result = json.loads(self.cli(expected, options=["--format", "json"], **kwargs))
        self.assertEqual(result["status"], "review" if expected else "ok")
        effects = result["effects"]
        delta = result["delta"]
        self.assertEqual(sum(map(Fraction, effects.values())), Fraction(delta["displayed"]))
        self.assertEqual(sum(Fraction(g["effect"]) for g in result["groups"]),
                         Fraction(delta["raw"]))
        return result

    def test_comparable_by_key(self):
        result = self.json_result()
        self.assertEqual(result["delta"]["displayed"], "31/10")
        self.assertEqual((result["after"]["n"], result["after"]["d"]), (54, 65))
        self.assertEqual([g["key"] for g in result["groups"]], ["North", "South"])
        self.assertEqual(result["after"]["excluded"], 1)
        self.assertFalse(result["flags"])

    def test_only_precision_changes(self):
        result = self.json_result(contract="rounding", before="after")
        self.assertEqual(result["delta"]["raw"], "0")
        self.assertEqual({k: v for k, v in result["effects"].items() if v != "0"},
                         {"rounding": "-1/10"})

    def test_same_numbers_different_population(self):
        result = self.json_result(1, contract="drift", after="before")
        self.assertEqual(result["flags"], ["population_changed"])
        self.assertEqual(result["delta"]["displayed"], "0")

    def test_scope_change_and_chinese_html(self):
        result = self.json_result(1, contract="scope")
        self.assertEqual(result["flags"], ["population_changed", "denominator_column_changed",
                                            "inclusion_changed"])
        self.assertEqual(result["effects"]["joined"], "-245/22")
        self.assertEqual(result["effects"]["left"], "-70/33")
        output = self.cli(1, "scope", options=["--lang", "zh", "--html", self.report])
        self.assertIn("需复核", output)
        self.assertIn("-12.700000", output)
        html = self.report.read_text(encoding="utf-8")
        for word in ("zh-CN", "分母", "North", "West", "South", "67.3%", "-12.7"):
            self.assertIn(word, html)
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(self.report.stat().st_mode) & 0o077, 0)

    def test_reported_residual_is_not_rounding(self):
        result = self.json_result(1, contract="mismatch")
        self.assertEqual(result["flags"], ["after_mismatch"])
        self.assertEqual(result["effects"]["unexplained"], "2/5")
        self.assertEqual(result["effects"]["rounding"], "3/130")

    def test_no_reports_for_invalid_inputs(self):
        for name, fragment in (("zero", "positive"), ("duplicate", "duplicate"),
                               ("absent", "file")):
            with self.subTest(name=name):
                error = self.cli(2, after=name, options=["--html", self.report])
                self.assertIn(fragment, error)
                self.assertFalse(self.report.exists())

    def test_no_clobber_or_implicit_directories(self):
        self.report.write_text("private", encoding="utf-8")
        for dest in (self.report, self.root / "out.csv", self.root / "sub" / "r.html"):
            self.cli(2, options=["--html", dest])
        self.assertEqual(self.report.read_text(encoding="utf-8"), "private")
        self.assertEqual(list(self.root.iterdir()), [self.report])

    def test_existing_symlink_is_never_followed(self):
        target = self.root / "absent"
        try:
            self.report.symlink_to(target)
        except (OSError, NotImplementedError):
            self.skipTest("Creating symlinks is unavailable on this runner")
        self.cli(2, options=["--html", self.report])
        self.assertTrue(self.report.is_symlink())
        self.assertFalse(target.exists())
        target.write_bytes(b"unchanged")
        self.cli(2, options=["--html", self.report])
        self.assertTrue(self.report.is_symlink())
        self.assertEqual(target.read_bytes(), b"unchanged")

    def test_html_is_inert_and_does_not_copy_ignored_fields(self):
        label = '<img src=x onerror="bad()"> & 东'
        data = self.root / "input.csv"
        data.write_text('area,n,d,memo\n"<img src=x onerror=""bad()""> & 东",1,3,PRIVATE\n'
                        'IGNORED,0,0,PRIVATE\n', encoding="utf-8")
        spec = dict(group="area", numerator="n", denominator="d",
                    population=label, include=[label], places=2)
        contract = self.root / "rules.json"
        contract.write_text(json.dumps(dict(version=1, metric="</title><script>bad()</script>",
                                            before=spec, after=spec)), encoding="utf-8")
        output = self.cli(0, contract, data, data, ["--html", self.report])
        self.assertIn("33.33% (calculated)", output)
        doc = self.report.read_text(encoding="utf-8")
        parser = ReportReader()
        parser.feed(doc)
        self.assertFalse(parser.tags & {"script", "img", "link", "form", "iframe", "base", "a"})
        self.assertFalse(parser.attrs & {"src", "href", "onerror", "onclick"})
        self.assertIn(label, parser.words)
        self.assertIn("default-src 'none'", doc)
        for item in ("IGNORED", "PRIVATE", str(self.root)):
            self.assertNotIn(item, doc + output)

    def test_disjoint_groups_are_accounted_once(self):
        spec = json.loads((EXAMPLES / "contract.json").read_text(encoding="utf-8"))
        for side, groups in (("before", ["North"]), ("after", ["West"])):
            spec[side]["include"] = groups
            del spec[side]["reported_percent"]
        path = self.root / "rules.json"
        path.write_text(json.dumps(spec), encoding="utf-8")
        result = self.json_result(1, contract=path)
        for key in ("numerator", "denominator", "rounding", "unexplained"):
            self.assertEqual(result["effects"][key], "0")
        self.assertEqual(result["delta"]["displayed"], "-135/2")

    def test_rounding_can_reverse_the_direction_of_change(self):
        coarse = self.root / "coarse.csv"
        fine = self.root / "fine.csv"
        coarse.write_text("key,n,d\nA,795,1000\n", encoding="utf-8")
        fine.write_text("key,n,d\nA,796,1000\n", encoding="utf-8")
        rule = dict(group="key", numerator="n", denominator="d",
                    population="scheduled", include=["A"])
        contract = self.root / "rules.json"
        for before, after, lang, warning in (
            (coarse, fine, "en", "opposite direction"),
            (fine, coarse, "zh", "方向相反"),
        ):
            with self.subTest(lang=lang):
                spec = dict(version=1, metric="Rate",
                            before=dict(rule, places=int(before == fine)),
                            after=dict(rule, places=int(after == fine)))
                contract.write_text(json.dumps(spec), encoding="utf-8")
                report = self.root / f"{lang}.html"
                text = self.cli(0, contract, before, after, ["--lang", lang, "--html", report])
                self.assertIn(warning, text)
                self.assertIn(warning, report.read_text(encoding="utf-8"))

    def test_hidden_change_and_tiny_nonzero_effect(self):
        old = self.root / "old.csv"
        new = self.root / "new.csv"
        old.write_text("key,n,d\nA,1,1000000000\n", encoding="utf-8")
        new.write_text("key,n,d\nA,2,1000000000\n", encoding="utf-8")
        rule = dict(group="key", numerator="n", denominator="d",
                    population="scheduled", include=["A"], places=1)
        path = self.root / "rules.json"
        path.write_text(json.dumps(dict(version=1, metric="Rate", before=rule, after=rule)),
                        encoding="utf-8")
        text = self.cli(0, path, old, new, ["--html", self.report])
        self.assertIn("Rounding hid", text)
        self.assertIn("+<0.000001", text)
        self.assertIn("+&lt;0.000001", self.report.read_text(encoding="utf-8"))

    def test_malformed_json_and_invalid_csv_leave_no_output(self):
        contract = self.root / "bad.json"
        contract.write_text('{"metric":"SECRET","metric":"SECRET"}', encoding="utf-8")
        err = self.cli(2, contract, options=["--format", "json", "--html", self.report])
        self.assertIn("duplicate JSON key", err)
        self.assertNotIn("SECRET", err)
        bad = self.root / "bad.csv"
        bad.write_bytes(b"\xff")
        err = self.cli(2, after=bad, options=["--html", self.report])
        self.assertIn("UTF-8", err)
        self.assertFalse(self.report.exists())


if __name__ == "__main__":
    unittest.main()

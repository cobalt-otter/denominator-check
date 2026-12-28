"""Tests for --groups-csv publication and --print-schema contract output."""

import csv
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

from dencheck.__main__ import main
from dencheck.core import (
    InputError,
    _ObjectPairs,
    _contract,
    _validate_spec,
    compare,
    contract_schema,
)
from dencheck.output import write_groups

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
CSV_HEADER = ["group", "kind", "before_n", "before_d", "after_n", "after_d", "effect"]
SIDE_REQUIRED = {"population", "group", "numerator", "denominator", "include", "places"}


def pairs_tree(value):
    if isinstance(value, dict):
        return _ObjectPairs((k, pairs_tree(v)) for k, v in value.items())
    if isinstance(value, list):
        return [pairs_tree(v) for v in value]
    return value


def matches_schema(value, schema):
    """Minimal stdlib checker for the keywords emitted by contract_schema."""
    kind = schema.get("type")
    if kind == "object" and not isinstance(value, dict):
        return False
    if kind == "array" and not isinstance(value, list):
        return False
    if kind == "string" and not isinstance(value, str):
        return False
    if kind == "integer" and type(value) is not int:
        return False
    if "const" in schema and value != schema["const"]:
        return False
    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0):
            return False
        if "pattern" in schema and re.search(schema["pattern"], value) is None:
            return False
    if type(value) is int:
        if "minimum" in schema and value < schema["minimum"]:
            return False
        if "maximum" in schema and value > schema["maximum"]:
            return False
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            return False
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            return False
        if schema.get("uniqueItems"):
            encoded = [json.dumps(item, sort_keys=True) for item in value]
            if len(set(encoded)) != len(encoded):
                return False
        items = schema.get("items")
        if items is not None and not all(matches_schema(v, items) for v in value):
            return False
    if isinstance(value, dict):
        if any(key not in value for key in schema.get("required", ())):
            return False
        props = schema.get("properties", {})
        if schema.get("additionalProperties") is False:
            if any(key not in props for key in value):
                return False
        for key, subschema in props.items():
            if key in value and not matches_schema(value[key], subschema):
                return False
    return True


class GroupsAndSchemaTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="dencheck v12 ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.before = self.root / "before.csv"
        self.after = self.root / "after.csv"
        self.contract = self.root / "contract.json"
        # Before: 3/10 = 30 pp; after: 3/12 = 25 pp. A, =SUM(1) common, B left, C joined.
        self.before.write_text(
            "g,n,d\nA,1,4\nB,1,2\n=SUM(1),1,4\n", encoding="utf-8")
        # B is present but excluded in after, so row["after"] is still None.
        self.after.write_text(
            "g,n,d\nA,1,2\nC,1,8\nB,0,10\n=SUM(1),1,2\n", encoding="utf-8")
        side_before = dict(group="g", numerator="n", denominator="d",
                           population="scheduled", include=["A", "B", "=SUM(1)"],
                           places=2)
        side_after = dict(group="g", numerator="n", denominator="d",
                          population="scheduled", include=["A", "C", "=SUM(1)"],
                          places=2)
        self.spec = dict(version=1, metric="On-time rate",
                         before=side_before, after=side_after)
        self.save_contract()
        self.csv_out = self.root / "groups 明细.csv"

    def save_contract(self, spec=None):
        self.contract.write_text(
            json.dumps(self.spec if spec is None else spec), encoding="utf-8")

    def run_cli(self, args, cwd=ROOT):
        proc = subprocess.run(
            [sys.executable, "-B", "-m", "dencheck", *[str(a) for a in args]],
            cwd=cwd, env={**os.environ, "PYTHONPATH": str(ROOT)},
            capture_output=True, encoding="utf-8", timeout=15,
        )
        self.assertNotIn("Traceback", proc.stderr)
        return proc

    def run_main(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main([str(a) for a in argv])
        return code, out.getvalue(), err.getvalue()

    def fixture_args(self):
        return [self.before, self.after, "--contract", self.contract]

    def read_csv_rows(self, path):
        raw = path.read_bytes()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
        with path.open("r", encoding="utf-8-sig", newline="") as stream:
            return list(csv.reader(stream))

    def test_groups_csv_header_bom_and_exact_rows(self):
        expected = compare(self.before, self.after, self.contract)
        proc = self.run_cli(self.fixture_args() + ["--groups-csv", self.csv_out])
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertEqual(proc.stderr, "")
        self.assertTrue(proc.stdout)
        rows = self.read_csv_rows(self.csv_out)
        self.assertEqual(rows[0], CSV_HEADER)
        self.assertEqual(len(rows), 1 + len(expected["groups"]))
        for csv_row, group in zip(rows[1:], expected["groups"]):
            key = group["key"]
            if key.startswith("="):
                key = "'" + key
            before, after = group["before"], group["after"]
            self.assertEqual(csv_row, [
                key, group["kind"],
                "" if before is None else str(before[0]),
                "" if before is None else str(before[1]),
                "" if after is None else str(after[0]),
                "" if after is None else str(after[1]),
                group["effect"],
            ])
        self.assertEqual(sum(Fraction(r[6]) for r in rows[1:]),
                         Fraction(expected["delta"]["raw"]))

    def test_groups_csv_none_sides_are_empty_columns(self):
        proc = self.run_cli(self.fixture_args() + ["--groups-csv", self.csv_out])
        self.assertEqual(proc.returncode, 1, proc.stderr)
        by_group = {r[0]: r for r in self.read_csv_rows(self.csv_out)[1:]}
        self.assertEqual(by_group["B"], ["B", "left", "1", "2", "", "", "-25/6"])
        self.assertEqual(by_group["C"], ["C", "joined", "", "", "1", "8", "-65/6"])
        self.assertEqual(by_group["A"][2:6], ["1", "4", "1", "2"])

    def test_groups_csv_formula_injection_via_cli(self):
        keys = ["=1+1", "+x", "-x", "@x"]
        text = "g,n,d\n" + "".join(f"{k},1,4\n" for k in keys)
        self.before.write_text(text, encoding="utf-8")
        self.after.write_text(text, encoding="utf-8")
        side = dict(group="g", numerator="n", denominator="d",
                    population="scheduled", include=keys, places=1)
        self.spec = dict(version=1, metric="Rate", before=side, after=dict(side))
        self.save_contract()
        proc = self.run_cli(self.fixture_args() + ["--groups-csv", self.csv_out])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        rows = self.read_csv_rows(self.csv_out)[1:]
        self.assertEqual([r[0] for r in rows],
                         ["'=1+1", "'+x", "'-x", "'@x"])

    def test_write_groups_direct_whitespace_formula_tuple_and_fraction(self):
        target = self.root / "direct.csv"
        write_groups(target, [
            dict(key="  =2+2", kind="common", before=(1, 4), after=(1, 2),
                 effect="5/24"),
            dict(key="\t@cmd", kind="joined", before=None, after=[2, 8], effect="0"),
        ])
        with target.open("r", encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.reader(stream))
        self.assertEqual(rows[0], CSV_HEADER)
        self.assertEqual(rows[1], ["  '=2+2", "common", "1", "4", "1", "2", "5/24"])
        self.assertEqual(rows[2], ["\t'@cmd", "joined", "", "", "2", "8", "0"])

    def test_groups_csv_rejects_non_csv_suffix(self):
        for name in ("out.txt", "out", "out.html"):
            dest = self.root / name
            proc = self.run_cli(self.fixture_args() + ["--groups-csv", dest])
            self.assertEqual(proc.returncode, 2)
            self.assertEqual(proc.stdout, "")
            self.assertIn(".csv", proc.stderr)
            self.assertNotIn(str(self.root), proc.stderr)
            self.assertFalse(dest.exists())

    def test_groups_csv_refuses_existing_file(self):
        self.csv_out.write_text("private", encoding="utf-8")
        proc = self.run_cli(self.fixture_args() + ["--groups-csv", self.csv_out])
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")
        self.assertNotIn(str(self.root), proc.stderr)
        self.assertEqual(self.csv_out.read_text(encoding="utf-8"), "private")
        self.assertFalse(list(self.root.glob(".dencheck-*")))

    def test_groups_csv_refuses_symlink(self):
        target = self.root / "absent-target"
        try:
            self.csv_out.symlink_to(target)
        except (OSError, NotImplementedError):
            self.skipTest("symlink creation unavailable")
        for _ in range(2):
            proc = self.run_cli(self.fixture_args() + ["--groups-csv", self.csv_out])
            self.assertEqual(proc.returncode, 2)
            self.assertEqual(proc.stdout, "")
            self.assertTrue(self.csv_out.is_symlink())
        self.assertFalse(target.exists())
        target.write_bytes(b"unchanged")
        proc = self.run_cli(self.fixture_args() + ["--groups-csv", self.csv_out])
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(target.read_bytes(), b"unchanged")

    def test_groups_csv_rejects_missing_parent_without_part_files(self):
        dest = self.root / "missing-subdir" / "g.csv"
        proc = self.run_cli(self.fixture_args() + ["--groups-csv", dest])
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")
        self.assertNotIn(str(self.root), proc.stderr)
        self.assertFalse(dest.parent.exists())
        self.assertFalse(list(self.root.glob(".dencheck-*")))

    def test_groups_csv_preflight_html_exists_blocks_csv(self):
        html = self.root / "existing.html"
        html.write_text("keep", encoding="utf-8")
        proc = self.run_cli(self.fixture_args() + [
            "--groups-csv", self.csv_out, "--html", html])
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")
        self.assertNotIn(str(self.root), proc.stderr)
        self.assertFalse(self.csv_out.exists())
        self.assertEqual(html.read_text(encoding="utf-8"), "keep")
        self.assertFalse(list(self.root.glob(".dencheck-*")))

    def test_groups_csv_preflight_csv_exists_blocks_html(self):
        html = self.root / "fresh.html"
        self.csv_out.write_text("keep csv", encoding="utf-8")
        proc = self.run_cli(self.fixture_args() + [
            "--groups-csv", self.csv_out, "--html", html])
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")
        self.assertFalse(html.exists())
        self.assertEqual(self.csv_out.read_text(encoding="utf-8"), "keep csv")

    def test_groups_csv_preflight_html_suffix_and_missing_parent_block_csv(self):
        for html in (self.root / "bad.txt", self.root / "no-dir" / "ok.html"):
            proc = self.run_cli(self.fixture_args() + [
                "--groups-csv", self.csv_out, "--html", html])
            self.assertEqual(proc.returncode, 2)
            self.assertEqual(proc.stdout, "")
            self.assertFalse(self.csv_out.exists())
            self.assertFalse(html.exists())
            self.assertFalse(list(self.root.glob(".dencheck-*")))

    def test_markdown_stdout_and_exit_unchanged_with_groups_csv(self):
        for contract, expected_code in (("contract.json", 0), ("scope.json", 1)):
            with self.subTest(contract=contract):
                base = [EXAMPLES / "before.csv", EXAMPLES / "after.csv",
                        "--contract", EXAMPLES / contract, "--format", "markdown"]
                plain = self.run_cli(base)
                target = self.root / f"{contract}.csv"
                combined = self.run_cli(base + ["--groups-csv", target])
                self.assertEqual(plain.returncode, expected_code)
                self.assertEqual(combined.returncode, plain.returncode)
                self.assertEqual(combined.stdout, plain.stdout)
                self.assertEqual(combined.stderr, "")
                self.assertTrue(target.is_file())

    def test_demo_and_html_with_groups_csv(self):
        html = self.root / "demo.html"
        proc = self.run_cli(["--demo", "--groups-csv", self.csv_out, "--html", html])
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertTrue(html.is_file())
        self.assertTrue(self.csv_out.is_file())
        self.assertIn("REVIEW", proc.stdout)

    def test_write_groups_atomic_cleanup_and_concurrent_winner(self):
        target = self.root / "atomic.csv"
        with patch("os.fsync", side_effect=OSError("storage full")):
            with self.assertRaises(OSError):
                write_groups(target, [])
        self.assertEqual(list(self.root.glob(".dencheck-*")), [])
        self.assertFalse(target.exists())

        publish = "os.rename" if os.name == "nt" else "os.link"
        with patch(publish, side_effect=PermissionError("read only")):
            with self.assertRaises(PermissionError):
                write_groups(target, [])
        self.assertFalse(target.exists())
        self.assertEqual(list(self.root.glob(".dencheck-*")), [])

        def claim_name(_):
            target.write_text("other writer", encoding="utf-8")

        with patch("os.fsync", side_effect=claim_name):
            with self.assertRaises(FileExistsError):
                write_groups(target, [])
        self.assertEqual(target.read_text(encoding="utf-8"), "other writer")
        self.assertEqual(list(self.root.glob(".dencheck-*")), [])

    def test_groups_csv_invalid_input_writes_no_files(self):
        self.after.write_text("g,n,d\nA,9,1\n", encoding="utf-8")
        html = self.root / "never.html"
        proc = self.run_cli(self.fixture_args() + [
            "--groups-csv", self.csv_out, "--html", html])
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")
        self.assertFalse(self.csv_out.exists())
        self.assertFalse(html.exists())

    def test_compare_groups_dict_shape_unchanged(self):
        result = compare(self.before, self.after, self.contract)
        self.assertEqual(len(result["groups"]), 4)
        for row in result["groups"]:
            self.assertEqual(set(row), {"key", "kind", "before", "after", "effect"})
        self.assertIsInstance(result["groups"][0]["before"], list)
        self.assertIn(None, [row["before"] for row in result["groups"]])

    def test_print_schema_alone_cli_and_empty_cwd(self):
        with tempfile.TemporaryDirectory() as empty:
            proc = self.run_cli(["--print-schema"], cwd=Path(empty))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(proc.stderr, "")
            self.assertEqual(list(Path(empty).iterdir()), [])
        schema = json.loads(proc.stdout)
        self.assertEqual(schema["$schema"],
                         "https://json-schema.org/draft/2020-12/schema")
        self.assertEqual(schema["required"], ["version", "metric", "before", "after"])
        self.assertIs(schema["additionalProperties"], False)
        props = schema["properties"]
        self.assertEqual(set(props), {"version", "metric", "before", "after"})
        self.assertNotIn("label", props)
        self.assertNotIn("metrics", props)
        self.assertEqual(props["version"], {"type": "integer", "const": 1})
        self.assertEqual(props["metric"]["type"], "string")
        self.assertEqual(props["metric"]["minLength"], 1)
        self.assertEqual(proc.stdout, json.dumps(
            contract_schema(), ensure_ascii=False, indent=2) + "\n")

    def test_print_schema_in_process_and_no_shared_mutable_side_dicts(self):
        code, out, err = self.run_main(["--print-schema", "--lang", "zh"])
        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        self.assertEqual(json.loads(out), contract_schema())
        first = contract_schema()
        self.assertIsNot(first["properties"]["before"], first["properties"]["after"])
        first["properties"]["before"]["required"].append("mutated")
        self.assertNotIn("mutated", first["properties"]["after"]["required"])
        self.assertNotIn("mutated", contract_schema()["properties"]["before"]["required"])

    def test_schema_fields_match_contract_structure_exactly(self):
        schema = contract_schema()
        for name in ("before", "after"):
            side = schema["properties"][name]
            self.assertEqual(set(side["required"]), SIDE_REQUIRED)
            self.assertIs(side["additionalProperties"], False)
            self.assertEqual(set(side["properties"]), SIDE_REQUIRED | {"reported_percent"})
            include = side["properties"]["include"]
            self.assertEqual(include["items"]["type"], "string")
            self.assertEqual(include["minItems"], 1)
            self.assertIs(include["uniqueItems"], True)
            places = side["properties"]["places"]
            self.assertEqual((places["type"], places["minimum"], places["maximum"]),
                             ("integer", 0, 6))
            reported = side["properties"]["reported_percent"]
            self.assertEqual(reported["pattern"], r"^[0-9]{1,3}(?:\.[0-9]{1,6})?$")

    def test_schema_structural_samples_against_validate_spec_and_contract(self):
        schema = contract_schema()
        side_schema = schema["properties"]["before"]
        base = dict(group="g", numerator="n", denominator="d",
                    population="P", include=["A"], places=2)

        def check_side(side, expected_ok):
            self.assertEqual(matches_schema(side, side_schema), expected_ok)
            try:
                _validate_spec(pairs_tree(side), "contract.before")
                py_ok = True
            except InputError:
                py_ok = False
            self.assertEqual(py_ok, expected_ok)

        valid = [dict(base),
                 dict(base, places=0, include=["A", "B"], reported_percent="0"),
                 dict(base, places=6, reported_percent="100.000000"),
                 dict(base, reported_percent="83.123456")]
        for item in valid:
            check_side(item, True)

        invalid = []
        for key in base:
            broken = dict(base)
            del broken[key]
            invalid.append(broken)
        invalid.extend([
            dict(base, unknown=1), dict(base, include=[]), dict(base, include="A"),
            dict(base, include=["A", "A"]), dict(base, include=[1]),
            dict(base, places=True), dict(base, places=1.0),
            dict(base, places=-1), dict(base, places=7),
            dict(base, reported_percent="1/2"), dict(base, reported_percent="1e1"),
            dict(base, reported_percent="0.0000001"), dict(base, reported_percent=80),
            dict(base, reported_percent="100%"),
        ])
        for item in invalid:
            with self.subTest(side=item):
                check_side(item, False)

        def check_root(doc, expected_ok):
            self.assertEqual(matches_schema(doc, schema), expected_ok)
            self.save_contract(doc)
            try:
                _contract(self.contract)
                py_ok = True
            except InputError:
                py_ok = False
            self.assertEqual(py_ok, expected_ok)

        full = dict(version=1, metric="Rate", before=base, after=dict(base))
        check_root(full, True)
        for bad in (
            dict(full, metrics=[]), dict(full, version=True), dict(full, version=2),
            dict(full, metric=""), {k: v for k, v in full.items() if k != "after"},
            dict(full, after=dict(base, label="x")),
        ):
            check_root(bad, False)

    def test_schema_documents_python_only_rules(self):
        schema = contract_schema()
        side_schema = schema["properties"]["before"]
        base = dict(group="g", numerator="n", denominator="d",
                    population="P", include=["A"], places=2)
        # Regex allows >100 and minLength allows padded labels; Python rejects both.
        over = dict(base, reported_percent="100.000001")
        self.assertTrue(matches_schema(over, side_schema))
        with self.assertRaises(InputError):
            _validate_spec(pairs_tree(over), "contract.before")
        padded = dict(base, population=" North")
        self.assertTrue(matches_schema(padded, side_schema))
        with self.assertRaises(InputError):
            _validate_spec(pairs_tree(padded), "contract.before")
        self.assertIn("Python", side_schema["properties"]["reported_percent"]["description"])
        self.assertIn("Python", side_schema["properties"]["population"]["description"])

    def test_print_schema_conflicts_exit_2_without_stdout_or_files(self):
        html = self.root / "conflict.html"
        csv_out = self.root / "conflict.csv"
        cases = [
            ["--demo"],
            [self.before],
            [self.before, self.after],
            ["--contract", self.contract],
            ["--html", html],
            ["--groups-csv", csv_out],
            ["--", str(self.before)],
        ]
        for extra in cases:
            with self.subTest(extra=extra):
                proc = self.run_cli(["--print-schema", *extra])
                self.assertEqual(proc.returncode, 2)
                self.assertEqual(proc.stdout, "")
                self.assertNotIn(str(self.root), proc.stderr)
        self.assertFalse(html.exists())
        self.assertFalse(csv_out.exists())
        code, out, _ = self.run_main(["--print-schema", "--unknown"])
        self.assertEqual(code, 2)
        self.assertEqual(out, "")


if __name__ == "__main__":
    unittest.main()

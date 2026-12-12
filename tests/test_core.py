import json
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

from dencheck.core import InputError, compare


HEADER = "team,passed,eligible\n"
SPEC = dict(group="team", numerator="passed", denominator="eligible",
            population="eligible entries", include=["A", "B"], places=1)


class CompareTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.before = root / "old.csv"
        self.after = root / "new.csv"
        self.contract = root / "contract.json"
        for path in (self.before, self.after):
            path.write_text(HEADER + "A,1,2\nB,1,1\n", encoding="utf-8")
        self.spec = dict(version=1, metric="Pass rate", before=SPEC.copy(), after=SPEC.copy())

    def run_case(self):
        self.contract.write_text(json.dumps(self.spec), encoding="utf-8-sig")
        result = compare(self.before, self.after, self.contract)
        self.assertEqual(result, json.loads(json.dumps(result)))
        return result

    def test_common_and_rounding(self):
        self.after.write_text(HEADER + "B,1,2\nA,2,2\n", encoding="utf-8")
        self.spec["after"].update(include=["B", "A"], places=0, reported_percent="75.00")
        result = self.run_case()
        self.assertEqual(result["flags"], [])
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["delta"], dict(raw="25/3", rounded="83/10", displayed="83/10"))
        self.assertEqual(result["effects"], dict(numerator="175/6", denominator="-125/6",
                         joined="0", left="0", rounding="-1/30", unexplained="0"))
        self.assertEqual([g["effect"] for g in result["groups"]], ["175/6", "-125/6"])

    def test_changed_definition_and_membership(self):
        self.spec["after"].update(group="key", numerator="ok", denominator="all",
                                  population="all entries", include=["C", "B"])
        self.after.write_text("key,ok,all\nA,NA,NA\nB,0,1\nC,2,3\n", encoding="utf-8")
        result = self.run_case()
        self.assertEqual(result["status"], "review")
        self.assertEqual(result["flags"], ["population_changed", "denominator_column_changed",
                         "numerator_column_changed", "group_column_changed", "inclusion_changed"])
        self.assertEqual(result["after"]["excluded"], 1)
        self.assertEqual(result["groups"], [
            dict(key="A", kind="left", before=[1, 2], after=None, effect="25/6"),
            dict(key="B", kind="common", before=[1, 1], after=[0, 1], effect="-175/6"),
            dict(key="C", kind="joined", before=None, after=[2, 3], effect="25/3"),
        ])
        self.assertEqual(result["effects"]["left"], "25/6")
        self.assertEqual(result["effects"]["joined"], "25/3")
        self.assertEqual(sum(map(Fraction, result["effects"].values())), Fraction("-16.7"))

    def test_reported_mismatch_is_checked_even_if_errors_cancel(self):
        for name in ("before", "after"):
            self.spec[name]["reported_percent"] = "66.666667"
        result = self.run_case()
        self.assertEqual(result["flags"], ["before_mismatch", "after_mismatch"])
        self.assertEqual(result["effects"]["unexplained"], "0")
        self.spec["after"].pop("reported_percent")
        self.assertEqual(self.run_case()["effects"]["unexplained"], "33333/1000000")

    def test_half_up_and_large_counts(self):
        self.before.write_text(HEADER + "A,1,16\nB,0,0\n", encoding="utf-8")
        self.after.write_text(HEADER + "A,6249999999999999,100000000000000000\nB,0,0\n",
                              encoding="utf-8")
        result = self.run_case()
        self.assertEqual(result["before"]["rounded"], "63/10")
        self.assertEqual(result["after"]["rounded"], "31/5")

    def test_bom_quoted_key_and_multiline_ignored_column(self):
        self.spec["before"]["include"] = ["东,北"]
        self.before.write_bytes(('team,passed,eligible,note\r\n"东,北",01,02,"x\r\ny"\r\n'
                                 'B,-,?,-\r\n').encode("utf-8-sig"))
        result = self.run_case()
        self.assertEqual(result["before"]["raw"], "50")
        self.assertEqual(result["before"]["excluded"], 1)

    def test_bad_contract_values(self):
        for field, values in {
            "include": [[], "A", [1], ["A", "A"], [" A"], ["\ud800"], ["A\u200b"], ["\t"]],
            "places": [True, 1.0, -1, 7],
            "reported_percent": [None, 67, "1/2", "0.0000001", "１", "100.01", "1%", "1e1"],
            "population": ["", " ", "a\nb", "a\u2028b", "a\u2066"],
            "numerator": ["eligible", False], "unknown": [None],
        }.items():
            for value in values:
                with self.subTest(field=field, value=value), self.assertRaisesRegex(InputError, "after"):
                    self.spec["after"] = {**SPEC, field: value}
                    self.run_case()

    def test_bad_json(self):
        for data in (b'{"version":1,"version":2}', b"[]", b"{", b"\xff",
                     json.dumps({**self.spec, "version": True}).encode()):
            self.contract.write_bytes(data)
            with self.subTest(data=data), self.assertRaisesRegex(InputError, "contract"):
                compare(self.before, self.after, self.contract)

    def test_bad_csv_no_sensitive_details(self):
        for data in ("", "team,passed,passed\n", "team,passed,\n", "team,passed,x\n",
                     HEADER + "A,0,0\nB,0,0", HEADER + "A,2,1\nB,1,1",
                     HEADER + "A,1,2", HEADER + "A,1,2,3", HEADER + 'A,1,"2',
                     HEADER + "A,1,2\nB,1,1\nsecret,?,?\nsecret,?,?",
                     HEADER + "A,1,2\nB,1,1\n secret,?,?"):
            self.after.write_text(data, encoding="utf-8")
            with self.subTest(data=data), self.assertRaisesRegex(InputError, "after") as exc:
                self.run_case()
            self.assertNotIn("secret", str(exc.exception))
            self.assertNotIn(str(self.after), str(exc.exception))

    def test_invalid_numerators(self):
        for cell in ("", "00 ", "-0", "+1", "１", "0.1", "1e1", "0" * 19, "secret"):
            self.before.write_text(HEADER + f"A,{cell},2\nB,1,1", encoding="utf-8")
            with self.subTest(cell=cell), self.assertRaisesRegex(InputError, "before record 2 numerator"):
                self.run_case()

    def test_nonfile_and_invalid_encoding(self):
        self.before.write_bytes(b"\xff")
        with self.assertRaisesRegex(InputError, "before"):
            self.run_case()
        with self.assertRaisesRegex(InputError, "before"):
            compare(self.before.parent, self.after, self.contract)

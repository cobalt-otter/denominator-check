"""Locate bad inputs in either language without repeating the caller's data."""

from fractions import Fraction
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from dencheck.core import InputError, compare


HEADER = "team,n,d,note\n"
ROWS = HEADER + 'A,1,2,"PRIVATE\ntext"\nB,0,0,PRIVATE\n'


class InputTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="PRIVATE")
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.before = root / "PRIVATE-old.csv"
        self.after = root / "PRIVATE-new.csv"
        self.contract = root / "PRIVATE-rules.json"
        for path in (self.before, self.after):
            path.write_text(ROWS, encoding="utf-8")
        side = dict(group="team", numerator="n", denominator="d",
                    population="PRIVATE", include=["A", "B"], places=6)
        self.spec = dict(version=1, metric="PRIVATE", before=side.copy(), after=side.copy())
        self.save_contract()

    def save_contract(self):
        self.contract.write_text(json.dumps(self.spec), encoding="utf-8")

    def check_error(self, en, zh):
        with self.assertRaises(InputError) as caught:
            compare(self.before, self.after, self.contract)
        error = caught.exception
        self.assertEqual(str(error), error.describe("en"))
        for lang, expected in (("en", en), ("zh", zh)):
            message = error.describe(lang)
            self.assertNotIn("PRIVATE", message)
            self.assertNotIn(str(self.before.parent), message)
            for fragment in expected:
                self.assertIn(fragment, message)

    def test_csv_positions_count_records_including_multiline_fields(self):
        for data, en, zh in (
            (ROWS + "\n", ("after record 4", "blank"), ("新版", "第 4 条记录", "空行")),
            (ROWS + "PRIVATE,1\n", ("record 4", "expected 4 fields", "got 2"),
             ("第 4 条记录", "4 列", "2 列")),
            (ROWS + "PRIVATE,1,1,?,?\n", ("expected 4 fields", "got 5"), ("4 列", "5 列")),
            (ROWS + "PRIVATE,?,?,?\nPRIVATE,?,?,?\n", ("record 5", "duplicate group", "record 4"),
             ("第 5 条记录", "分组重复", "第 4 条记录")),
            (HEADER + "A,PRIVATE,1,?\n", ("record 2 numerator", "digits"),
             ("第 2 条记录", "分子", "数字")),
            (HEADER + "A,3,1,?\n", ("record 2", "exceeds"), ("分子", "分母")),
            (HEADER + "A,1,1,?\n", ("missing group", "include[1]"), ("分组", "include[1]")),
            (HEADER + "A,0,0,?\nB,0,0,?\n", ("positive", "include"), ("分母", "大于 0")),
        ):
            with self.subTest(en=en):
                self.after.write_text(data, encoding="utf-8")
                self.check_error(en, zh)

    def test_header_errors_do_not_echo_names(self):
        for header, en, zh in (
            ("", ("missing header",), ("表头",)),
            ("team,PRIVATE,d,PRIVATE", ("duplicate header", "2", "4"), ("表头", "2", "4")),
            ("team,n,d, PRIVATE", ("header column 4",), ("表头", "第 4 列")),
            ("team,n,PRIVATE", ("missing denominator column", "before.denominator"),
             ("分母", "before.denominator")),
        ):
            with self.subTest(en=en):
                self.before.write_text(header, encoding="utf-8")
                self.check_error(en, zh)

    def test_corruption_and_encoding(self):
        self.before.write_bytes(b"PRIVATE\xff")
        self.check_error(("before", "UTF-8", "CSV"), ("旧版", "UTF-8", "重新"))
        self.before.write_text(ROWS + 'C,1,2,"PRIVATE', encoding="utf-8")
        self.check_error(("invalid CSV", "line 5", "quote"), ("第 5 行", "引号"))
        self.contract.write_bytes(b"PRIVATE\xff")
        self.check_error(("contract", "UTF-8", "JSON"), ("契约", "UTF-8", "重新"))
        self.contract.write_bytes(b'{\n"PRIVATE":}')
        self.check_error(("line 2", "column 11"), ("第 2 行", "第 11 列"))

    def test_contract_locations_distinguish_fields_from_array_indices(self):
        replacement = dict(self.spec["after"])
        for change, en, zh in (
            (dict(include=["A", "B", "A"]), ("include[2]", "include[0]"),
             ("重复", "include[2]", "include[0]")),
            (dict(PRIVATE="ignored"), ("contract.after", "unknown field", "7", "reported_percent"),
             ("contract.after", "第 7 个字段", "reported_percent")),
            (dict(reported_percent="PRIVATE"), ("contract.after.reported_percent", "100"),
             ("contract.after.reported_percent", "100", "字符串")),
        ):
            with self.subTest(en=en):
                self.spec["after"] = {**replacement, **change}
                self.save_contract()
                self.check_error(en, zh)
        del replacement["denominator"]
        self.spec["after"] = {**replacement, "PRIVATE": "d"}
        self.save_contract()
        self.check_error(("contract.after", "missing denominator"), ("contract.after", "缺少", "denominator"))
        self.contract.write_text('{"version":1,"metric":"PRIVATE","before":{},'
                                 '"after":{"group":"PRIVATE","group":"PRIVATE"}}'.replace(
                                     '"before":{}', '"before":' + json.dumps(self.spec["before"])),
                                 encoding="utf-8")
        self.check_error(("contract.after", "duplicate JSON key", "2"), ("contract.after", "重复", "2"))

    def test_controls_rejected_including_on_excluded_groups(self):
        for marker in ("\x01", "\x7f", "\u0085", "\u200b"):
            with self.subTest(marker=marker):
                self.before.write_text(ROWS + f"PRIVATE{marker}X,?,?,?\n", encoding="utf-8")
                self.check_error(("before record 4 group", "controls"), ("旧版", "第 4 条记录", "控制"))

    def test_exact_change_when_totals_exceed_eighteen_digits(self):
        maximum = 10**18 - 1
        for path, count in ((self.before, maximum - 1), (self.after, maximum)):
            path.write_text(HEADER + f"A,{count},{maximum},?\nB,1,2,?\n", encoding="utf-8")
        result = compare(self.before, self.after, self.contract)
        change = Fraction(100, maximum + 2)
        self.assertEqual(result["after"]["n"], 10**18)
        self.assertEqual(result["delta"], dict(raw=str(change), rounded="0", displayed="0"))
        self.assertEqual(result["effects"]["rounding"], str(-change))

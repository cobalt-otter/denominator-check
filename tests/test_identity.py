"""Check the accounting independently of the production coefficients."""

from fractions import Fraction
import json
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
import unittest

from dencheck.core import compare


class IdentityTests(unittest.TestCase):
    def test_random_editions_reverse_exactly(self):
        rng = Random(487)
        with TemporaryDirectory() as root:
            root = Path(root)
            paths = [root / "a.csv", root / "b.csv"]
            contract = root / "contract.json"
            for _ in range(100):
                sides = []
                totals = []
                common = []
                for path in paths:
                    rows = {}
                    for key in ("shared", path.stem):
                        d = rng.randint(1, 10000)
                        rows[key] = (rng.randint(0, d), d)
                    path.write_text("key,n,d\n" + "".join(
                        f"{k},{n},{d}\n" for k, (n, d) in rows.items()), encoding="utf-8")
                    sides.append(dict(group="key", numerator="n", denominator="d",
                                      population="eligible", include=list(rows),
                                      places=rng.randrange(7)))
                    totals.append(tuple(map(sum, zip(*rows.values()))))
                    common.append(rows["shared"])

                def run(i, j):
                    spec = dict(version=1, metric="Test", before=sides[i], after=sides[j])
                    contract.write_text(json.dumps(spec), encoding="utf-8")
                    return compare(paths[i], paths[j], contract)

                forward, reverse = run(0, 1), run(1, 0)
                changes = {k: Fraction(v) for k, v in forward["effects"].items()}
                for key, value in changes.items():
                    other = {"left": "joined", "joined": "left"}.get(key, key)
                    self.assertEqual(value, -Fraction(reverse["effects"][other]))
                (n0, d0), (n1, d1) = totals
                actual = Fraction(100 * n1, d1) - Fraction(100 * n0, d0)
                self.assertEqual(actual, Fraction(forward["delta"]["raw"]))
                # Average the two orders of updating the common numerator.
                dn = common[1][0] - common[0][0]
                left_first = Fraction(100 * (n0 + dn), d0) - Fraction(100 * n0, d0)
                right_first = Fraction(100 * n1, d1) - Fraction(100 * (n1 - dn), d1)
                self.assertEqual(changes["numerator"], (left_first + right_first) / 2)
                self.assertEqual(sum(changes.values()), Fraction(forward["delta"]["displayed"]))

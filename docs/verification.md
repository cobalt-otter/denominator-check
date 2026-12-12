# Reproducible verification

These are observations from the synthetic examples, recorded on 2026-12-12
on macOS 27.2.1 arm64 with CPython 3.9.6 and 3.15.2. Both interpreters ran
the 23 tests and all seven CLI cases below. Neither local run skipped a test.
The [Actions workflow](../.github/workflows/check.yml) defines separate
hosted jobs. See the [run history](https://github.com/cobalt-otter/denominator-check/actions)
for their status.

Run from the repository root. The second command intentionally exits 1.

```sh
python3 -B -m unittest discover -s tests -v
python3 -B -m dencheck examples/before.csv examples/after.csv --contract examples/scope.json --format json
```

For each row substitute the CSV and JSON names under `examples/` in the second command.
The displayed difference is after minus before in percentage points.

| Before | After | Contract | Exit | Observed |
| --- | --- | --- | ---: | --- |
| before.csv | after.csv | contract.json | 0 | +3.1, including +3/130 from rounding |
| after.csv | after.csv | rounding.json | 0 | −0.1 from rounding alone, raw change zero |
| before.csv | after.csv | scope.json | 1 | −12.7, population, denominator column and inclusion changed |
| before.csv | before.csv | drift.json | 1 | 0, only the population label changed |
| before.csv | after.csv | mismatch.json | 1 | +3.5, including +0.4 unexplained in the new edition |
| before.csv | zero.csv | contract.json | 2 | Included denominator total must be positive |
| before.csv | duplicate.csv | contract.json | 2 | Duplicate group in the fourth record |

The scope example returned these exact contributions. They sum to −127/10.

```json
{
  "numerator": "230/33",
  "denominator": "-425/66",
  "joined": "-245/22",
  "left": "-70/33",
  "rounding": "3/110",
  "unexplained": "0"
}
```

## Windows output paths

The [first CI run](https://github.com/cobalt-otter/denominator-check/actions/runs/48907715088)
exposed a difference in exclusive creation on Windows. A dangling link at
the report destination allowed creation of its target. The writer now
checks the final directory entry with `lstat` before opening exclusively.
The CLI regression test covers both absent and existing link targets. Use a
trusted parent directory. This check does not defend against another process
concurrently replacing directory entries.

## What the tests cover

* [CLI](../tests/test_cli.py) calls the real module in subprocesses. It checks
  both languages, invalid input, no overwrite, symlinks where supported,
  Unicode paths, inert HTML, excluded-data privacy, tiny changes, disjoint
  groups and exact reconciliation.
* [Parsing and arithmetic](../tests/test_core.py) covers BOMs, quoting, strict
  contract fields, duplicate keys, half-up boundaries, large counts, error
  redaction and two wrong reports whose errors cancel in the difference.
* [Reversal](../tests/test_identity.py) generates 100 deterministic pairs.
  It checks exact sign reversals, swaps entrants with exits, and independently
  averages the two numerator update orders.

The Chinese scope report was also opened locally in Microsoft Edge to inspect
the headline, review notice, signed bars, membership table and definitions.
The CSV and JSON snippets in the [Chinese guide](zh-CN.md) were executed as
a separate example. Their displayed change was +3.1 pp. No production data,
live account records or external services are used by the comparison.


# Changelog

## 1.2.0

- Add `--groups-csv NEW.csv` to export per-group `group,kind,before_n,before_d,after_n,after_d,effect`
  rows with exact percentage-point fractions, UTF-8 BOM, formula-injection protection on group names,
  and exclusive atomic publication. Destination preflight for `--groups-csv` and `--html` runs before
  either file is written.
- Add `--print-schema` to print the draft 2020-12 JSON Schema of the version 1 denominator contract
  without reading or writing files. Combining it with input files, `--demo`, `--contract`, `--html`
  or `--groups-csv` returns exit 2 without stdout output.
- Bump `dencheck.__version__` to 1.2.0.

## 1.3.0

- Add `--json-out NEW.json` exclusive atomic JSON export with unified preflight and inode-matched rollback alongside `--groups-csv` and `--html`.
- Add `--max-delta-pp PP` exact-threshold exit-code gate on `abs(Fraction(result["delta"]["raw"]))`.
- Bump `dencheck.__version__` to 1.3.0.

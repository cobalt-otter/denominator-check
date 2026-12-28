# Denominator Check

**Did the rate change, or did the definition change?** Compare a single percentage
across two CSV summaries. A JSON contract says who counted in each edition.
The report separates changes in counts, included groups, rounding and any
remaining discrepancy. It works offline with the Python standard library.

**同名比例，分母还是同一个吗？** 用两份 CSV 汇总表和一份 JSON 契约，把显示值的差异逐项算清楚。只需分组计数，无需明细数据。可生成离线中文报告。

[中文指南](docs/zh-CN.md) · [Calculation](docs/method.md) · [Test evidence](docs/verification.md) · [Prior art](PRIOR-ART.md) · [MITNC-1.0](LICENSE)

## Output formats and input bounds

Use `--format text` (default), `--format json` or `--format markdown` (escaped Markdown summary for terminals, PRs or Job Summaries). `--html NEW.html` can still be combined with any format. Exit codes stay `0` comparable, `1` review and `2` invalid input/I/O. / 新增 `--format markdown` 输出适合粘贴到 PR 的转义摘要表，退出码不变。

Safety bounds (exceeding any bound returns exit 2 without partial output): contract JSON ≤ 2 MiB, each CSV ≤ 64 MiB, `include` ≤ 50,000 groups, and ≤ 200,000 CSV data rows per file. Only regular non-FIFO files are read; files are opened once and verified from their descriptor. / 安全上限：契约 ≤2 MiB、每份 CSV ≤64 MiB、`include` ≤50,000 组、数据行 ≤200,000 行。

## A report worth checking

Two delivery reports both say *On-time delivery*. One counts dispatched parcels on
North and South. The next counts all scheduled parcels on North and West.

| What the reader sees | Before | After |
| --- | ---: | ---: |
| Counted on time | 48 | 37 |
| Counted in total | 60 dispatched | 55 scheduled |
| Published | 80.0% | 67.3% |

The **−12.7 percentage point** change does not establish a decline in service.
Both the population and the route list changed. The report shows how the
numbers add up and flags the comparison for review. Recompute both rates
under one definition before drawing conclusions.

## Quick start

Download and extract the repository or clone it. Open a terminal in the
folder containing `dencheck/`. Use Python 3.9 or later. No package install,
account, web server or network is needed to run it. On Windows replace
`python3` with `py -3`.

For a first run, try `python3 -m dencheck --demo`. This built-in synthetic
case intentionally returns **REVIEW** (1). Add `--html demo.html` to keep
the report, or run `python3 -m dencheck --help` to see the file arguments.
Keep the bundled `examples/` directory beside `dencheck/` for demo mode.

```sh
python3 -m dencheck examples/before.csv examples/after.csv --contract examples/contract.json --html comparison.html
```

Open `comparison.html` directly. This first example uses the same rules in
both editions. It prints **OK**, 80.0% → 83.1%, and exits 0. Now reproduce
the changed rules above.

```sh
python3 -m dencheck examples/before.csv examples/after.csv --contract examples/scope.json --html review.html
```

Expect **REVIEW** and exit 1. The HTML is still created. Use a new filename
on each run, or omit `--html` for terminal output only. For exact values,
add `--format json`. See `python3 -m dencheck --help`.

## 中文快速开始

解压源码，在含有 `dencheck` 文件夹的目录打开终端。需要 Python 3.9 或更高版本，无需安装第三方库。Windows 下把 `python3` 换成 `py -3`。

直接运行 `python3 -m dencheck --demo --lang zh` 可查看内置示例，预期返回 1。使用 `--help --lang zh` 查看中文帮助。

```sh
python3 -m dencheck examples/before.csv examples/after.csv --contract examples/scope.json --lang zh --html review-zh.html
```

双击 `review-zh.html`。本例故意改了分母和计入路线，显示「需复核」并返回 1。
将 `scope.json` 换成 `contract.json`，另选一个输出文件名，即可看到口径一致的例子。详见[如何填写自己的契约](docs/zh-CN.md)。

## Use your own summaries

1. Prepare two UTF-8 comma-separated files. Each group has one row and a
   stable key. Use disjoint groups. Leave subtotal and grand total rows out
   of the inclusion lists. The numerator must be a subset of the denominator.
2. Copy [the contract](examples/contract.json). Set the metric name once.
   Under both `before` and `after`, map the three headers, describe the
   denominator population and list exactly which groups counted. Use the
   actual rules in each edition, even when they differ.
3. Set the number of decimal places and optionally transcribe each published
   percentage as text. Omit `reported_percent` when unavailable. The tool
   then labels that headline as calculated. It cannot verify an absent value.
4. Run the command with your paths. Quote paths that contain spaces. Read
   the review flags before attributing any change to performance.

| Per-edition field | Accepted value |
| --- | --- |
| `group`, `numerator`, `denominator` | Three distinct, exact header names |
| `population` | Explicit eligibility rule, such as "All scheduled parcels". A changed label triggers review even when counts match. |
| `include` | Nonempty array of unique group keys as strings. Order has no effect on totals. |
| `places` | Integer 0–6. Round half up after dividing the totals. |
| `reported_percent` | Optional decimal string from `"0"` to `"100"`, at most six decimals, without a percent sign. Supply `"80.0"` for 80%. |

The root keys are `version` (integer 1), `metric`, `before` and `after`.
Unknown or duplicate fields are errors. Text is exact and case-sensitive.
Details and formulas are in [the method](docs/method.md).

## Interpreting the result

| Exit | Meaning |
| ---: | --- |
| 0 | Declared population, columns and groups agree. Any supplied rates match. Counts and precision may change. |
| 1 | Review a definition, column name, group list or reported rate. The report remains available. |
| 2 | Invalid input, CLI usage or I/O error. Correct it and rerun. |
| 130 | Interrupted. Check whether the report was already saved before retrying. |

A column rename can be harmless. A population change can go unreported.
The tool checks declared rules and summary arithmetic. It cannot infer a
hidden filter, detect overlapping people or establish cause. Use one
bounded proportion per run. Rates per person-hour, weighted surveys and
averages of row percentages require other methods.

**Privacy.** Use local paths. The CLI reads only the files you name. The
HTML has no scripts, external assets or telemetry. Output can contain metric
names, headers, population rules, included group labels and counts. Inspect
it before sharing. Keep private data outside the checkout. Choose an existing
output directory you trust. The CLI rejects existing reports and final
symlinks. It follows parent directories normally. Shell redirection can
truncate files before Python starts.

The writer stages the report in the same directory and publishes it after
a successful flush. On macOS and Linux the destination must support hard
links. Windows uses a non-replacing rename. After a forced shutdown, check
for private `.dencheck-*.part` files before sharing a folder.

## Development

```sh
python3 -B -m unittest discover -s tests -v
```

All [fixtures](examples/) are synthetic. The [CI matrix](.github/workflows/check.yml)
targets macOS, Windows and Linux. Check the [evidence](docs/verification.md)
or an individual Actions run for actual results.

## Related tools

[csv-diff](https://github.com/simonw/csv-diff) shows which rows changed.
[Great Expectations](https://docs.greatexpectations.io/docs/core/define_expectations/)
organizes data assertions, and [Frictionless](https://framework.frictionlessdata.io/docs/guides/validating-data.html)
checks tabular data. [MetricProof](https://github.com/AtomicGlance/metricproof)
also checks metric definitions and compares audits. Our narrow question is
how much of the difference between two displayed percentages comes from
each count, group boundary and rounding decision. See the
[comparison and search notes](PRIOR-ART.md).

本分支中本项目有权授权的原创材料使用 [MITNC-1.0](LICENSE)。已发布的旧版、第三方组件和单独标注许可的快照，均保留各自的原许可。


Per-group CSV and contract schema: add `--groups-csv NEW.csv` to write one row per
compared group with columns `group,kind,before_n,before_d,after_n,after_d,effect`.
`effect` is the exact percentage-point fraction (for example `5/24` or `-25/6`), and
an uncounted side leaves its numerator and denominator cells empty. The file is UTF-8
with BOM for spreadsheet tools, prefixes formula-triggering group names with `'`, and
is published atomically without replacing an existing file or symlink (`.csv` suffix
required). When combined with `--html`, both destinations are checked before either
file is written. Run `--print-schema` alone to print a draft 2020-12 JSON Schema of the
contract to stdout (exit 0); combining it with input files or output options exits 2.


## JSON export and maximum-change gating (1.3.0)

`--json-out NEW.json` writes the complete comparison object (`ensure_ascii=False, indent=2` plus newline) to a new `.json` file without replacing existing files or symlinks. With `--groups-csv` and `--html`, all destinations are preflighted before any file is written and published in groups -> JSON -> HTML order; if a later write fails, files published by this run are rolled back by matching `(st_dev, st_ino)` identity. Preflight/write errors exit 2 with empty stdout and no echoed paths.

`--max-delta-pp PP` accepts a non-negative plain decimal (at most 2 decimal places) and sets exit code to `1` when `abs(Fraction(result["delta"]["raw"])) > PP` (equality passes). Review stays exit 1, exit codes 2/130 are unchanged, and report files and stdout are still produced on a gate exit 1. Combining either option with `--print-schema` exits 2.

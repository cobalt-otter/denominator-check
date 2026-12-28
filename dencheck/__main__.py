"""Command-line interface for dencheck."""

import argparse
from decimal import Decimal, InvalidOperation
from fractions import Fraction
import json
import os
import re
import sys
from pathlib import Path

from . import __version__
from .core import InputError, compare, contract_schema
from .display import text_report
from .output import write_groups, write_json, write_report
from .report import render


_DELTA_LIMIT_RE = re.compile(r"[0-9]+(?:\.[0-9]{1,2})?")


def _language(argv):
    # Help and argument errors may occur before argparse reaches --lang.
    probe = argparse.ArgumentParser(add_help=False, allow_abbrev=False, exit_on_error=False)
    probe.add_argument("--lang")
    try:
        opts, _ = probe.parse_known_args(argv)
    except argparse.ArgumentError:
        return "en"
    return "zh" if opts.lang == "zh" else "en"


def _start(zh):
    command = ("py -3" if os.name == "nt" else "python3") + " -m dencheck"
    suffix = " --lang zh" if zh else ""
    intro = ("内置示例故意改变分母，预期结果为「需复核」（退出码 1）。" if zh else
             "Try a changed denominator. Expect REVIEW (exit 1) in the demo.")
    return (f"{intro}\n"
            f"  {command} --demo{suffix}\n"
            f"  {command} BEFORE.csv AFTER.csv --contract FILE.json{suffix}\n"
            f"  {command} --help{suffix}")


def _parser(zh):
    def tr(en, cn):
        return cn if zh else en

    parser = argparse.ArgumentParser(
        prog="dencheck", usage=argparse.SUPPRESS, allow_abbrev=False,
        add_help=False, exit_on_error=False, formatter_class=argparse.RawDescriptionHelpFormatter,
        description=tr("Explain a rate change from two CSV summaries and a JSON contract.",
                       "用两版 CSV 汇总表与 JSON 分母契约解释比例变化。")
        + "\n\n" + tr("Usage", "用法") + "\n" + _start(zh),
        epilog=tr("Exit codes  0 comparable, 1 review, 2 input or I/O error, 130 interrupted.",
                  "退出码  0 可比较，1 需复核，2 输入或读写错误，130 已中断。"),
    )
    parser.add_argument("files", type=Path, nargs="*", help=argparse.SUPPRESS)
    options = parser.add_argument_group(tr("Options", "选项"))
    options.add_argument("--demo", action="store_true",
                         help=tr("use bundled examples instead of input files", "用内置示例，无需输入文件"))
    options.add_argument("--contract", type=Path, metavar="FILE.json",
                         help=tr("denominator contract for your two CSVs", "两版 CSV 的分母契约"))
    options.add_argument("--html", type=Path, metavar="FILE.html",
                         help=tr("create a local report without overwriting", "另存本地报告，不覆盖已有文件"))
    options.add_argument("--groups-csv", dest="groups_csv", type=Path, metavar="NEW.csv",
                         help=tr("create a per-group CSV without overwriting",
                                 "另存各分组贡献 CSV，不覆盖已有文件"))
    options.add_argument("--json-out", dest="json_out", type=Path, metavar="NEW.json",
                         help=tr("create a full JSON result file without overwriting",
                                 "另存完整 JSON 结果文件，不覆盖已有文件"))
    options.add_argument("--max-delta-pp", dest="max_delta_pp", metavar="PP",
                         help=tr("exit 1 when abs(raw delta in pp) exceeds this non-negative threshold",
                                 "舍入前百分点差绝对值超过该非负阈值时退出码置 1"))
    options.add_argument("--print-schema", action="store_true",
                         help=tr("print the contract JSON Schema and exit",
                                 "打印契约的 JSON Schema 后退出"))
    options.add_argument("--format", choices=["text", "json", "markdown"], default="text",
                         help=tr("stdout format (default text)", "终端输出格式（默认 text）"))
    options.add_argument("--lang", choices=["en", "zh"], default="en",
                         help=tr("language for help, text and HTML (default en)", "帮助、文本和 HTML 语言（默认 en）"))
    options.add_argument("-h", "--help", action="help", help=tr("show this help", "显示帮助"))
    options.add_argument("--version", action="version", version=f"%(prog)s {__version__}",
                         help=tr("show the version", "显示版本号"))
    return parser


def _error(message, code=2):
    print(f"dencheck: {message}", file=sys.stderr)
    return code


def _output_message(option, kind, tr):
    if kind == "suffix":
        if option == "--groups-csv":
            return tr("--groups-csv requires a .csv extension.",
                      "--groups-csv 文件名请用 .csv 后缀。")
        if option == "--json-out":
            return tr("--json-out requires a .json extension.",
                      "--json-out 文件名请用 .json 后缀。")
        return tr("--html requires a .html or .htm extension.",
                  "--html 文件名请用 .html 或 .htm 后缀。")
    if kind == "exists":
        if option == "--groups-csv":
            return tr("Groups CSV destination already exists. Choose a new name or omit --groups-csv.",
                      "分组 CSV 目标已存在。请换一个文件名或去掉 --groups-csv。")
        if option == "--json-out":
            return tr("JSON destination already exists. Choose a new name or omit --json-out.",
                      "JSON 目标已存在。请换一个文件名或去掉 --json-out。")
        return tr("HTML destination already exists. Choose a new name or omit --html.",
                  "HTML 目标已存在。请换一个文件名或去掉 --html。")
    if kind == "parent":
        if option == "--groups-csv":
            return tr("Choose an existing directory for --groups-csv.",
                      "请为 --groups-csv 选择已有的目录。")
        if option == "--json-out":
            return tr("Choose an existing directory for --json-out.",
                      "请为 --json-out 选择已有的目录。")
        return tr("Choose an existing directory for --html.",
                  "请为 --html 选择已有的目录。")
    if option == "--groups-csv":
        return tr("Cannot save groups CSV. Choose a writable local directory. "
                  "macOS and Linux need hard link support.",
                  "无法保存分组 CSV。请选择可写的本地目录。macOS 和 Linux 需要硬链接支持。")
    if option == "--json-out":
        return tr("Cannot save JSON. Choose a writable local directory. "
                  "macOS and Linux need hard link support.",
                  "无法保存 JSON。请选择可写的本地目录。macOS 和 Linux 需要硬链接支持。")
    return tr("Cannot save HTML. Choose a writable local directory. "
              "macOS and Linux need hard link support.",
              "无法保存 HTML。请选择可写的本地目录。macOS 和 Linux 需要硬链接支持。")


def _destination_error(destination, suffixes, option, tr):
    if destination.suffix.lower() not in suffixes:
        return _output_message(option, "suffix", tr)
    try:
        destination.lstat()
    except FileNotFoundError:
        pass
    except OSError:
        return tr("Check output path access and parent directory.",
                  "请检查输出路径与父目录的访问权限。")
    else:
        return _output_message(option, "exists", tr)
    if not destination.parent.is_dir():
        return _output_message(option, "parent", tr)
    return None


def _delta_limit(text):
    """Parse a non-negative plain decimal with at most two places, exactly."""
    if len(text) > 32 or _DELTA_LIMIT_RE.fullmatch(text) is None:
        raise ValueError("invalid delta threshold")
    return Fraction(Decimal(text))


def _rollback(published):
    """Best-effort removal of files this run published, matched by inode.

    A path whose inode changed was replaced by someone else and is left alone.
    """
    for destination, st_dev, st_ino in reversed(published):
        try:
            info = destination.lstat()
            if info.st_dev == st_dev and info.st_ino == st_ino:
                destination.unlink()
        except OSError:
            pass


def _run(argv, lang):
    zh = lang == "zh"

    def tr(en, cn):
        return cn if zh else en

    # Older argparse versions can reinterpret names after -- on their second pass.
    end = argv.index("--") if "--" in argv else len(argv)
    try:
        args, unknown = _parser(zh).parse_known_intermixed_args(argv[:end])
    except argparse.ArgumentError as exc:
        hints = {
            "--format": tr("Use --format text, json or markdown.",
                           "请用 --format text、json 或 markdown。"),
            "--lang": tr("Use --lang en or --lang zh.", "请用 --lang en 或 --lang zh。"),
            "--contract": tr("Supply --contract FILE.json.", "请用 --contract 指定 JSON 契约文件。"),
            "--html": tr("Supply --html FILE.html.", "请用 --html 指定报告文件名。"),
            "--groups-csv": tr("Supply --groups-csv NEW.csv.", "请用 --groups-csv 指定输出 CSV 文件名。"),
            "--json-out": tr("Supply --json-out NEW.json.", "请用 --json-out 指定输出 JSON 文件名。"),
            "--max-delta-pp": tr("Supply --max-delta-pp PP with a non-negative decimal.",
                                 "请用 --max-delta-pp 指定非负十进制阈值。"),
        }
        return _error(hints.get(exc.argument_name, tr("Check options with --help.", "请用 --help 核对选项。")))
    args.files.extend(map(Path, argv[end + 1:]))
    if args.print_schema:
        if (unknown or args.files or args.demo or args.contract is not None
                or args.html is not None or args.groups_csv is not None
                or args.json_out is not None or args.max_delta_pp is not None):
            return _error(tr("Do not combine --print-schema with input files, --demo or output options.",
                             "请勿将 --print-schema 与输入文件、--demo 或输出选项一起使用。"))
        try:
            print(json.dumps(contract_schema(), ensure_ascii=False, indent=2), flush=True)
        except OSError:
            return _error(tr("Cannot write to standard output. Check the output destination.",
                             "无法写入标准输出，请检查输出目标。"))
        return 0
    if unknown or len(args.files) > 2:
        return _error(tr("Unknown option or extra argument. Check --help.",
                         "有未知选项或多余参数，请用 --help 核对。"))
    if args.demo:
        if args.files or args.contract:
            return _error(tr("Do not combine --demo with CSV files or --contract.",
                             "--demo 不能与 CSV 路径或 --contract 一起使用。"))
        examples = Path(__file__).resolve().parents[1] / "examples"
        args.files = [examples / "before.csv", examples / "after.csv"]
        args.contract = examples / "scope.json"
    elif not args.files and not args.contract:
        print(_start(zh), file=sys.stderr)
        return 2
    elif len(args.files) != 2 or not args.contract:
        return _error(tr("Provide BEFORE.csv AFTER.csv --contract FILE.json or use --demo.",
                         "请依次提供旧版和新版 CSV 及 --contract FILE.json，或用 --demo。"))

    if args.html and args.html.suffix.lower() not in {".html", ".htm"}:
        return _error(_output_message("--html", "suffix", tr))

    try:
        max_delta = None if args.max_delta_pp is None else _delta_limit(args.max_delta_pp)
    except (ValueError, InvalidOperation):
        return _error(tr("--max-delta-pp requires a non-negative plain decimal with at most 2 decimal places, such as 0 or 1.5.",
                         "--max-delta-pp 请填非负十进制数，最多两位小数，例如 0 或 1.5。"))

    try:
        result = compare(*args.files, args.contract)
    except InputError as exc:
        return _error(exc.describe(lang))
    except UnicodeError:
        return _error(tr("Check that the CSVs and contract use UTF-8.", "请将 CSV 和契约保存为 UTF-8。"))
    except OSError:
        return _error(tr("Check input file paths and read permissions.", "请检查输入文件路径和读取权限。"))

    # Unified preflight for all three exclusive targets: nothing is written until
    # every suffix, lstat absence (including dangling links) and parent dir pass.
    outputs = []
    if args.groups_csv:
        outputs.append((args.groups_csv, {".csv"}, "--groups-csv"))
    if args.json_out:
        outputs.append((args.json_out, {".json"}, "--json-out"))
    if args.html:
        outputs.append((args.html, {".html", ".htm"}, "--html"))
    for destination, suffixes, option in outputs:
        problem = _destination_error(destination, suffixes, option, tr)
        if problem is not None:
            return _error(problem)

    # Publish in groups -> json -> html order. Keep the writer signatures returning
    # None; record each published inode afterwards and roll back only our own files.
    published = []
    try:
        for destination, _, option in outputs:
            try:
                if option == "--groups-csv":
                    write_groups(destination, result["groups"])
                elif option == "--json-out":
                    write_json(destination, result)
                else:
                    write_report(destination, render(result, lang))
                info = destination.lstat()
            except FileExistsError:
                kind = "exists"
            except (FileNotFoundError, NotADirectoryError):
                kind = "parent"
            except (OSError, UnicodeError, ValueError):
                kind = "save"
            else:
                published.append((destination, info.st_dev, info.st_ino))
                continue
            _rollback(published)
            return _error(_output_message(option, kind, tr))
    except KeyboardInterrupt:
        _rollback(published)
        raise

    if args.format == "json":
        output = json.dumps(result, ensure_ascii=False, indent=2)
    elif args.format == "markdown":
        from .display import markdown_report

        output = markdown_report(result, lang)
    else:
        output = text_report(result, lang)
        if args.demo:
            output = tr("Demo with synthetic data. Expect REVIEW (exit 1).",
                        "合成数据示例，预期结果为「需复核」（退出码 1）。") + "\n" + output
    try:
        print(output, flush=True)
    except OSError:
        return _error(tr("Cannot write to standard output. Check the output destination.",
                         "无法写入标准输出，请检查输出目标。"))

    code = 1 if result["status"] == "review" else 0
    if max_delta is not None and abs(Fraction(result["delta"]["raw"])) > max_delta:
        code = 1
    return code


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")

    argv = sys.argv[1:] if argv is None else list(argv)
    lang = _language(argv)
    try:
        return _run(argv, lang)
    except KeyboardInterrupt:
        return _error("操作中断，未完成。请检查输出和报告文件。" if lang == "zh" else
                      "Interrupted before completion. Check the output and any report file.", 130)


if __name__ == "__main__":
    sys.exit(main())
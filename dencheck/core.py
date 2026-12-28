"""Read two aggregate tables and reconcile their percentage-point difference."""

import csv
import io
import json
import os
import re
import stat
import unicodedata
from contextlib import contextmanager
from fractions import Fraction
from pathlib import Path


CONTRACT_LIMIT = 2 * 1024 * 1024
CSV_LIMIT = 64 * 1024 * 1024
INCLUDE_LIMIT = 50_000
ROW_LIMIT = 200_000


class InputError(ValueError):
    """A problem with a user-supplied file, safe to describe in the CLI."""

    def __init__(self, en, zh=None):
        super().__init__(en)
        self._zh = zh or en

    def describe(self, lang):
        return self._zh if lang == "zh" else str(self)


_COLUMNS = ("group", "numerator", "denominator")
_LABELS = _COLUMNS + ("population",)
_COUNT = re.compile(r"[0-9]{1,18}")
_PERCENT = re.compile(r"[0-9]{1,3}(?:\.[0-9]{1,6})?")
_FILES_ZH = {"before": "旧版 before", "after": "新版 after", "contract": "契约 contract"}
_ROLES_ZH = {"group": "分组", "numerator": "分子", "denominator": "分母"}


def _error(where, en, zh, record=None, role=None, column=None):
    # Locations consist only of schema names and positions, never file contents.
    location = _FILES_ZH.get(where, where)
    if record is not None:
        where += f" record {record}"
        location += f" 第 {record} 条记录"
    if role:
        where += f" {role}"
        location += f"的{_ROLES_ZH[role]}"
    if column is not None:
        where += f" header column {column}"
        location += f" 表头第 {column} 列"
    return InputError(f"{where}: {en}", f"{location}：{zh}")


def _label(value, where, record=None, column=None):
    if isinstance(value, str) and value and value == value.strip():
        if value.isascii() and value.isprintable():
            return
        if not any(unicodedata.category(c) in {"Cc", "Cf", "Cs", "Zl", "Zp"}
                   for c in value):
            return
    raise _error(where, "expected nonblank, unpadded text without controls",
                 "请填写非空文本，去掉首尾空白、控制符和格式字符。",
                 record, "group" if record is not None else None, column)


class _ObjectPairs(tuple):
    """Preserve duplicate JSON fields until we know the object's schema path."""


def _fields(pairs, where, required, optional=()):
    if not isinstance(pairs, _ObjectPairs):
        raise _error(where, "expected a JSON object", "需要 JSON 对象，请用花括号包住字段。")
    obj = {}
    for i, (key, value) in enumerate(pairs, 1):
        if key in obj:
            raise _error(where, f"duplicate JSON key at field {i}. Keep one occurrence.",
                         f"第 {i} 个字段的键名重复，请只保留一项。")
        obj[key] = value
    for key in required:
        if key not in obj:
            raise _error(where, f"missing {key}. Add it or check the spelling.",
                         f"缺少 {key}，请补齐或检查拼写。")
    for i, key in enumerate(obj, 1):
        if key not in required and key not in optional:
            allowed = ", ".join(required + optional)
            raise _error(where, f"unknown field at position {i}. Allowed fields are {allowed}.",
                         f"第 {i} 个字段无法识别。可用字段为 {allowed}。")
    return obj


def _validate_spec(pairs, where):
    spec = _fields(pairs, where, _LABELS + ("include", "places"), ("reported_percent",))
    for key in _LABELS:
        _label(spec[key], f"{where}.{key}")
    if len({spec[key] for key in _COLUMNS}) != len(_COLUMNS):
        raise _error(where, "group, numerator and denominator columns must differ",
                     "请将 group、numerator 和 denominator 分别对应到不同的列。")
    keys = spec["include"]
    if not isinstance(keys, list) or not keys:
        raise _error(f"{where}.include", "expected a nonempty array of group keys",
                     "请用数组列出计入的分组，至少填写一个分组键。")
    if len(keys) > INCLUDE_LIMIT:
        raise _error(f"{where}.include", f"at most {INCLUDE_LIMIT} groups are supported",
                     f"计入分组最多支持 {INCLUDE_LIMIT} 个，请缩小范围。")
    seen = {}
    for i, key in enumerate(keys):
        _label(key, f"{where}.include[{i}]")
        if key in seen:
            raise _error(f"{where}.include[{i}]", f"repeated group from include[{seen[key]}]. "
                         "List each group once.", f"与 include[{seen[key]}] 的分组重复，请只保留一项。")
        seen[key] = i
    if type(spec["places"]) is not int or not 0 <= spec["places"] <= 6:
        raise _error(f"{where}.places", "expected an integer from 0 to 6",
                     "小数位数必须是 0 到 6 之间的整数。")
    if "reported_percent" in spec:
        value = spec["reported_percent"]
        # Parse as decimal text first. Fraction also accepts ratios and exponents.
        if (not isinstance(value, str) or not _PERCENT.fullmatch(value)
                or Fraction(value) > 100):
            raise _error(f"{where}.reported_percent", "expected a string from 0 to "
                         "100 with at most 6 decimal places, without %",
                         "请用双引号填写 0 到 100 的数字字符串，最多 6 位小数，不带百分号。")
    return spec


@contextmanager
def _open(path, where, max_bytes):
    """Open once, verify descriptor and bound bytes before parsing text."""
    stream = None
    buffer = None
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
        stream = os.fdopen(fd, "rb")
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise _error(where, "expected a regular file. Check the path and filename.",
                         "未找到普通文件，请检查路径和文件名。")
        if info.st_size > max_bytes:
            raise _error(where, f"input exceeds the {max_bytes}-byte limit",
                         f"输入文件超过 {max_bytes // 1024} KiB 大小限制。")
        buffer = io.BytesIO()
        total = 0
        while True:
            chunk = stream.read(min(1024 * 1024, max_bytes + 1 - total))
            if not chunk:
                break
            buffer.write(chunk)
            total += len(chunk)
            if total > max_bytes:
                raise _error(where, f"input exceeds the {max_bytes}-byte limit",
                             f"输入文件超过 {max_bytes // 1024} KiB 大小限制。")
        buffer.seek(0)
        with io.TextIOWrapper(buffer, encoding="utf-8-sig", newline="") as wrapper:
            yield wrapper
            buffer = None  # wrapper closed it on exit
    except InputError:
        raise
    except OSError:
        raise _error(where, "cannot open file. Check the path and read permissions.",
                     "无法打开文件，请检查路径和读取权限。") from None
    finally:
        if stream is not None:
            stream.close()
        if buffer is not None:
            buffer.close()


def _contract(path):
    try:
        with _open(path, "contract", CONTRACT_LIMIT) as stream:
            pairs = json.load(stream, object_pairs_hook=_ObjectPairs)
    except InputError:
        raise
    except json.JSONDecodeError as exc:
        raise _error("contract", f"invalid JSON at line {exc.lineno}, column {exc.colno}. "
                     "Check commas, quotes and brackets.",
                     f"第 {exc.lineno} 行第 {exc.colno} 列附近 JSON 无效，请检查逗号、引号和括号。") from None
    except UnicodeError:
        raise _error("contract", "cannot read UTF-8 JSON. Save the contract as UTF-8.",
                     "无法读取 UTF-8 JSON，请将契约重新保存为 UTF-8。") from None
    except OSError:
        raise _error("contract", "cannot read JSON file. Check file access.",
                     "无法读取 JSON 文件，请检查文件是否可访问。") from None
    except (ValueError, RecursionError):
        raise _error("contract", "invalid JSON. Check nesting and number lengths.",
                     "JSON 无效，请检查嵌套层数和数字长度。") from None

    obj = _fields(pairs, "contract", ("version", "metric", "before", "after"))
    if type(obj["version"]) is not int or obj["version"] != 1:
        raise _error("contract.version", "expected integer 1", "请填写整数 1。")
    _label(obj["metric"], "contract.metric")
    for name in ("before", "after"):
        obj[name] = _validate_spec(obj[name], f"contract.{name}")
    return obj


def _count(value, name, number, role):
    if not _COUNT.fullmatch(value):
        raise _error(name, "expected 1 to 18 unsigned ASCII digits",
                     "请填写 1 到 18 位半角数字，不带符号或分隔符。", number, role)
    return int(value)


def _read_rows(reader, spec, name):
    header = next(reader, None)
    if not header:
        raise _error(name, "missing header. Put column names on the first line.",
                     "缺少表头，请在首行填写列名。")
    positions = {}
    for i, field in enumerate(header, 1):
        _label(field, name, column=i)
        if field in positions:
            first = positions[field] + 1
            raise _error(name, f"duplicate header in columns {first} and {i}. Use unique names.",
                         f"表头第 {first} 列和第 {i} 列重名，请使用不同列名。")
        positions[field] = i - 1
    indices = {}
    for role in _COLUMNS:
        if spec[role] not in positions:
            raise _error(name, f"missing {role} column. Match {name}.{role} to the exact "
                         "CSV header and check the comma separator.",
                         f"找不到{_ROLES_ZH[role]}列，请核对 {name}.{role} 与表头是否完全一致，并用逗号分列。")
        indices[role] = positions[spec[role]]

    included = set(spec["include"])
    seen = {}
    counts = {}
    for number, row in enumerate(reader, 2):
        if number - 1 > ROW_LIMIT:
            raise _error(name, f"CSV exceeds the {ROW_LIMIT}-row limit",
                         f"CSV 数据行超过 {ROW_LIMIT} 行限制。")
        if not row or (len(row) == 1 and not row[0].strip()):
            raise _error(name, "blank record. Remove the empty line.", "请删除空行。", number)
        if len(row) != len(header):
            raise _error(name, f"expected {len(header)} fields, got {len(row)}. "
                         "Check commas and double quotes.",
                         f"应有 {len(header)} 列，实际 {len(row)} 列，请检查逗号和双引号。", number)
        key = row[indices["group"]]
        _label(key, name, number)
        if key in seen:
            raise _error(name, f"duplicate group from record {seen[key]}. Use one row per group.",
                         f"与第 {seen[key]} 条记录的分组重复，每组请只保留一条记录。", number)
        seen[key] = number
        if key in included:
            n = _count(row[indices["numerator"]], name, number, "numerator")
            d = _count(row[indices["denominator"]], name, number, "denominator")
            if n > d:
                raise _error(name, "numerator exceeds denominator. Check counts and column mapping.",
                             "分子大于分母，请核对计数与列名映射。", number)
            counts[key] = [n, d]
    for i, key in enumerate(spec["include"]):
        if key not in counts:
            raise _error(name, f"missing group from include[{i}]. Check case and leading zeros.",
                         f"找不到 include[{i}] 指定的分组，请核对大小写和前导零。")
    return counts, len(seen) - len(counts)


def _side(path, spec, name):
    try:
        with _open(path, name, CSV_LIMIT) as stream:
            reader = csv.reader(stream, strict=True)
            counts, excluded = _read_rows(reader, spec, name)
    except csv.Error:
        raise _error(name, f"invalid CSV near line {reader.line_num}. "
                     "Check double quotes and field length.",
                     f"第 {reader.line_num} 行附近的 CSV 无效，请检查双引号和字段长度。") from None
    except UnicodeError:
        raise _error(name, "cannot read UTF-8 CSV. Export the CSV as UTF-8.",
                     "无法读取 UTF-8 CSV，请将 CSV 重新导出为 UTF-8。") from None
    except OSError:
        raise _error(name, "cannot read CSV file. Check file access.",
                     "无法读取 CSV 文件，请检查文件是否可访问。") from None

    n = sum(pair[0] for pair in counts.values())
    d = sum(pair[1] for pair in counts.values())
    if d == 0:
        raise _error(name, "included denominator total must be positive. "
                     f"Check {name}.include and {name}.denominator.",
                     f"计入分组的合计分母必须大于 0，请核对 {name}.include 和 {name}.denominator。")
    raw = Fraction(100 * n, d)
    scale = 10 ** spec["places"]
    # Rates are nonnegative, so floor(x + 1/2) implements half-up exactly.
    rounded = Fraction((raw * scale + Fraction(1, 2)) // 1, scale)
    reported = spec.get("reported_percent")
    displayed = Fraction(reported) if reported is not None else rounded
    side = {key: spec[key] for key in _LABELS + ("places",)}
    side.update(reported_percent=reported, n=n, d=d, excluded=excluded,
                raw=str(raw), rounded=str(rounded), displayed=str(displayed))
    return side, counts


def _effects(before, after, keys, old, new, delta):
    # Average both orders of changing the numerator and denominator.
    a = 50 * (Fraction(1, before["d"]) + Fraction(1, after["d"]))
    b = Fraction(-50 * (before["n"] + after["n"]), before["d"] * after["d"])
    effects = dict.fromkeys(("numerator", "denominator", "joined", "left"), 0)
    groups = []
    for key in keys:
        n0, d0 = old.get(key, (0, 0))
        n1, d1 = new.get(key, (0, 0))
        en, ed = a * (n1 - n0), b * (d1 - d0)
        kind = "joined" if key not in old else "left" if key not in new else "common"
        if kind == "common":
            effects["numerator"] += en
            effects["denominator"] += ed
        else:
            effects[kind] += en + ed
        groups.append(dict(key=key, kind=kind, before=old.get(key),
                           after=new.get(key), effect=str(en + ed)))
    assert sum(effects.values()) == delta["raw"]
    effects["rounding"] = delta["rounded"] - delta["raw"]
    effects["unexplained"] = delta["displayed"] - delta["rounded"]
    assert sum(effects.values()) == delta["displayed"]
    return groups, {key: str(value) for key, value in effects.items()}


def compare(before: Path, after: Path, contract: Path) -> dict:
    """Return JSON-safe evidence with exact percentage units as fraction strings."""
    spec = _contract(contract)
    first, old = _side(before, spec["before"], "before")
    last, new = _side(after, spec["after"], "after")
    flags = []
    if first["population"] != last["population"]:
        flags.append("population_changed")
    for key in ("denominator", "numerator", "group"):
        if first[key] != last[key]:
            flags.append(f"{key}_column_changed")
    if old.keys() != new.keys():
        flags.append("inclusion_changed")
    for name, side in (("before", first), ("after", last)):
        if side["displayed"] != side["rounded"]:
            flags.append(f"{name}_mismatch")

    delta = {key: Fraction(last[key]) - Fraction(first[key])
             for key in ("raw", "rounded", "displayed")}
    keys = dict.fromkeys(spec["before"]["include"] + spec["after"]["include"])
    groups, effects = _effects(first, last, keys, old, new, delta)
    return dict(metric=spec["metric"], status="review" if flags else "ok",
                flags=flags, before=first, after=last, groups=groups,
                delta={key: str(value) for key, value in delta.items()}, effects=effects)


def contract_schema():
    """Return a draft 2020-12 JSON Schema for the version 1 contract."""
    label_note = (
        "Nonblank text without leading or trailing whitespace, control "
        "characters or formatting characters. Python enforces these exact "
        "label rules beyond the schema pattern/length."
    )

    def side_schema():
        # Build fresh dictionaries per call so before/after share no mutable state.
        return {
            "type": "object",
            "description": "group, numerator and denominator must be distinct column names (checked by Python).",
            "required": ["population", "group", "numerator", "denominator",
                         "include", "places"],
            "additionalProperties": False,
            "properties": {
                "population": {
                    "type": "string", "minLength": 1, "description": label_note,
                },
                "group": {
                    "type": "string", "minLength": 1, "description": label_note,
                },
                "numerator": {
                    "type": "string", "minLength": 1, "description": label_note,
                },
                "denominator": {
                    "type": "string", "minLength": 1, "description": label_note,
                },
                "include": {
                    "type": "array",
                    "items": {
                        "type": "string", "minLength": 1, "description": label_note,
                    },
                    "minItems": 1,
                    "maxItems": INCLUDE_LIMIT,
                    "uniqueItems": True,
                },
                "places": {"type": "integer", "minimum": 0, "maximum": 6},
                "reported_percent": {
                    "type": "string",
                    "pattern": r"^[0-9]{1,3}(?:\.[0-9]{1,6})?$",
                    "description": (
                        "Decimal percentage string without a % sign, 0 to 100, "
                        "at most 6 decimal places. The numeric value <= 100 bound "
                        "is enforced by Python in addition to the pattern."
                    ),
                },
            },
        }

    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Denominator Check contract (version 1)",
        "type": "object",
        "required": ["version", "metric", "before", "after"],
        "additionalProperties": False,
        "properties": {
            "version": {"type": "integer", "const": 1},
            "metric": {
                "type": "string", "minLength": 1,
                "description": "Metric label. " + label_note,
            },
            "before": side_schema(),
            "after": side_schema(),
        },
    }

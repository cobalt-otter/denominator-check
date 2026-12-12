"""Read two aggregate tables and reconcile their percentage-point difference."""

import csv
import json
import re
import unicodedata
from fractions import Fraction
from pathlib import Path


class InputError(ValueError):
    """A problem with a user-supplied file, safe to describe in the CLI."""


_COLUMNS = ("group", "numerator", "denominator")
_LABELS = _COLUMNS + ("population",)
_COUNT = re.compile(r"[0-9]{1,18}")
_PERCENT = re.compile(r"[0-9]{1,3}(?:\.[0-9]{1,6})?")


def _label(value, where):
    if (not isinstance(value, str) or not value or value != value.strip()
            or any(unicodedata.category(c) in {"Cc", "Cf", "Cs", "Zl", "Zp"}
                   for c in value)):
        raise InputError(f"{where}: expected nonblank, unpadded text without controls")


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise InputError("contract: duplicate JSON key")
        result[key] = value
    return result


def _fields(obj, where, required, optional=()):
    if not isinstance(obj, dict):
        raise InputError(f"{where}: expected a JSON object")
    for key in required:
        if key not in obj:
            raise InputError(f"{where}: missing {key}")
    if obj.keys() - set(required) - set(optional):
        raise InputError(f"{where}: unknown field")


def _validate_spec(spec, where):
    _fields(spec, where, _LABELS + ("include", "places"), ("reported_percent",))
    for key in _LABELS:
        _label(spec[key], f"{where}.{key}")
    if len({spec[key] for key in _COLUMNS}) != len(_COLUMNS):
        raise InputError(f"{where}: group, numerator and denominator columns must differ")
    keys = spec["include"]
    if not isinstance(keys, list) or not keys:
        raise InputError(f"{where}.include: expected a nonempty array")
    for i, key in enumerate(keys):
        _label(key, f"{where}.include[{i}]")
    if len(set(keys)) != len(keys):
        raise InputError(f"{where}.include: repeated group")
    if type(spec["places"]) is not int or not 0 <= spec["places"] <= 6:
        raise InputError(f"{where}.places: expected an integer from 0 to 6")
    if "reported_percent" in spec:
        value = spec["reported_percent"]
        # Parse as decimal text first. Fraction also accepts ratios and exponents.
        if (not isinstance(value, str) or not _PERCENT.fullmatch(value)
                or Fraction(value) > 100):
            raise InputError(f"{where}.reported_percent: expected a string from 0 to "
                             "100 with at most 6 decimal places, without %")


def _open(path, where):
    try:
        if not path.is_file():
            raise InputError(f"{where}: expected a regular file")
        return path.open("r", encoding="utf-8-sig", newline="")
    except OSError:
        raise InputError(f"{where}: cannot open file") from None


def _contract(path):
    try:
        with _open(path, "contract") as stream:
            obj = json.load(stream, object_pairs_hook=_unique_object)
    except InputError:
        raise
    except json.JSONDecodeError as exc:
        raise InputError(f"contract: invalid JSON at line {exc.lineno}, "
                         f"column {exc.colno}") from None
    except (OSError, ValueError, RecursionError):
        raise InputError("contract: cannot read UTF-8 JSON") from None

    _fields(obj, "contract", ("version", "metric", "before", "after"))
    if type(obj["version"]) is not int or obj["version"] != 1:
        raise InputError("contract.version: expected integer 1")
    _label(obj["metric"], "contract.metric")
    for name in ("before", "after"):
        _validate_spec(obj[name], f"contract.{name}")
    return obj


def _count(value, where):
    if not _COUNT.fullmatch(value):
        raise InputError(f"{where}: expected 1 to 18 unsigned ASCII digits")
    return int(value)


def _read_rows(reader, spec, name):
    header = next(reader, None)
    if not header:
        raise InputError(f"{name}: missing header")
    for i, field in enumerate(header, 1):
        _label(field, f"{name} header column {i}")
    if len(set(header)) != len(header):
        raise InputError(f"{name}: duplicate header")
    indices = {}
    for role in _COLUMNS:
        if spec[role] not in header:
            raise InputError(f"{name}: missing {role} column")
        indices[role] = header.index(spec[role])

    included = set(spec["include"])
    seen = set()
    counts = {}
    for number, row in enumerate(reader, 2):
        where = f"{name} record {number}"
        if len(row) != len(header):
            raise InputError(f"{where}: expected {len(header)} fields")
        key = row[indices["group"]]
        _label(key, f"{where} group")
        if key in seen:
            raise InputError(f"{where}: duplicate group")
        seen.add(key)
        if key in included:
            n = _count(row[indices["numerator"]], f"{where} numerator")
            d = _count(row[indices["denominator"]], f"{where} denominator")
            if n > d:
                raise InputError(f"{where}: numerator exceeds denominator")
            counts[key] = [n, d]
    for i, key in enumerate(spec["include"]):
        if key not in counts:
            raise InputError(f"{name}: missing group from include[{i}]")
    return counts, len(seen) - len(counts)


def _side(path, spec, name):
    try:
        with _open(path, name) as stream:
            reader = csv.reader(stream, strict=True)
            counts, excluded = _read_rows(reader, spec, name)
    except csv.Error:
        raise InputError(f"{name}: invalid CSV near line {reader.line_num}") from None
    except (UnicodeError, OSError):
        raise InputError(f"{name}: cannot read UTF-8 CSV") from None

    n = sum(pair[0] for pair in counts.values())
    d = sum(pair[1] for pair in counts.values())
    if d == 0:
        raise InputError(f"{name}: included denominator total must be positive")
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

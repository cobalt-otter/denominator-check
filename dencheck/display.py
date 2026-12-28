"""Human-readable summaries shared by the terminal and HTML report."""

import json
from fractions import Fraction


def fmt(value, places=4, signed=False):
    """Format exact values half up, preserving the sign of small changes."""
    number = Fraction(value)
    scale = 10 ** places
    units, remainder = divmod(abs(number.numerator) * scale, number.denominator)
    if 2 * remainder >= number.denominator:
        units += 1
    sign = "-" if number < 0 else "+" if signed and number else ""
    if not units and number:
        sign += "<"
        units = 1
    whole, fraction = divmod(units, scale)
    decimals = f".{fraction:0{places}d}" if places else ""
    return f"{sign}{whole}{decimals}"


_FLAGS = {
    "population_changed": ("The denominator population changed.", "分母所代表的总体变了。"),
    "denominator_column_changed": ("The denominator column changed.", "分母列变了。"),
    "numerator_column_changed": ("The numerator column changed.", "分子列变了。"),
    "group_column_changed": ("The grouping column changed.", "分组列变了。"),
    "inclusion_changed": ("The set of included groups changed.", "计入的分组变了。"),
    "before_mismatch": (
        "Before, the reported rate differs from the rounded calculation.",
        "旧版公布的比例与按约定舍入后的计算值不符。",
    ),
    "after_mismatch": (
        "After, the reported rate differs from the rounded calculation.",
        "新版公布的比例与按约定舍入后的计算值不符。",
    ),
}

_EFFECTS = {
    "numerator": ("Numerator in shared groups", "共同分组的分子变化"),
    "denominator": ("Denominator in shared groups", "共同分组的分母变化"),
    "joined": ("Groups added", "新计入的分组"),
    "left": ("Groups removed", "不再计入的分组"),
    "rounding": ("Rounding", "舍入影响"),
    "unexplained": ("Unexplained by counts and rounding", "计数和舍入无法解释的部分"),
}


def flag_text(code, lang):
    return _FLAGS[code][lang == "zh"]


def effect_text(code, lang):
    return _EFFECTS[code][lang == "zh"]


def _label(value):
    """Keep each user-provided label on one line, without terminal controls."""
    quoted = json.dumps(value, ensure_ascii=False)
    return "".join(c if c.isprintable() else ascii(c)[1:-1] for c in quoted)


def finding(result, lang):
    """Give the reader a next step or describe a display-only change."""
    def tr(en, zh):
        return zh if lang == "zh" else en

    if any(code.endswith("_changed") for code in result["flags"]):
        return tr(
            "Recalculate both rates with the same rules before interpreting the trend.",
            "请先统一两版口径和计入分组，再判断趋势。",
        )
    if result["flags"]:
        return tr(
            "Check each published value against its rounded rate, even if the gaps cancel.",
            "请逐版对照公布值和舍入值。即使两版偏差相互抵消，也要分别核查。",
        )
    raw = result["delta"]["raw"]
    shown = result["delta"]["displayed"]
    if raw == "0" and shown != "0":
        return tr("Only rounding changed the displayed rate.", "实际比例相同，显示值的差异全部来自舍入。")
    if raw != "0" and shown == "0":
        return tr("Rounding hid a change in the underlying rate.", "舍入掩盖了实际比例的变化。")
    if raw == "0":
        return tr("The rate is unchanged before and after rounding.", "两版比例在舍入前后均一致。")
    if (Fraction(raw) < 0) != (Fraction(shown) < 0):
        return tr(
            "Rounding makes the displayed rate move in the opposite direction. "
            "Compare both rates at the same precision.",
            "舍入后显示值与实际比例的变化方向相反。请用相同的小数位数比较两版比例。",
        )
    return tr(
        "Read the change in percentage points. Each group is weighted by its denominator.",
        "变化以百分点表示。每个分组的权重取决于该组的分母。",
    )


def text_report(result, lang):
    """Explain the contract, the rates and the contributions to their change."""
    def tr(en, zh):
        return zh if lang == "zh" else en

    def change(value):
        return fmt(value, places=6, signed=True) + tr(" pp", " 个百分点")

    review = result["status"] == "review"
    heading = tr("REVIEW", "需复核") if review else tr("OK", "通过")
    lines = [f"{heading}  {_label(result['metric'])}"]
    if review:
        lines.append(tr("Check before comparing the rates.", "直接比较两版比例前，请先核对以下变化。"))
        lines.extend("- " + flag_text(code, lang) for code in result["flags"])
    else:
        lines.append(tr("Declared definitions and included groups match.", "两版声明的口径和计入的分组一致。"))

    lines.append(finding(result, lang))

    for key, title in (("before", tr("Before", "旧版")), ("after", tr("After", "新版"))):
        side = result[key]
        places = side["places"]
        reported = side["reported_percent"]
        rounded = fmt(side["rounded"], places) + "%"
        shown = rounded if reported is None else str(reported) + "%"
        origin = tr("calculated", "计算值") if reported is None else tr("reported", "公布值")
        unit = tr("decimal place" if places == 1 else "decimal places", "位小数")
        lines.extend([
            "",
            f"{title}  {shown} ({origin})",
            f"  {_label(side['numerator'])} / {_label(side['denominator'])}"
            f" = {side['n']} / {side['d']} ≈ {fmt(side['raw'], max(6, places + 1))}%",
            f"  {tr('Population', '分母总体')}  {_label(side['population'])}",
            f"  {tr('Grouped by', '分组列')}  {_label(side['group'])}"
            f"    {tr('Rows excluded', '排除行数')}  {side['excluded']}",
            f"  {tr('Rounded', '舍入后')} ({places} {unit})  {rounded}",
        ])

    delta = result["delta"]
    lines.extend([
        "",
        f"{tr('Displayed change', '显示值变化')}  {change(delta['displayed'])}",
        f"  {tr('Before rounding', '舍入前变化')}  {change(delta['raw'])}"
        f"    {tr('After rounding', '舍入后变化')}  {change(delta['rounded'])}",
        "",
        tr("Contributions in percentage points (pp)", "各项对显示值变化的贡献（百分点）"),
    ])
    for code in _EFFECTS:
        lines.append(f"  {effect_text(code, lang)}  {change(result['effects'][code])}")
        if code in ("joined", "left"):
            for row in result["groups"]:
                if row["kind"] == code:
                    lines.append(f"    {_label(row['key'])}  {change(row['effect'])}")
    lines.append(tr(
        "Each contribution is rounded separately. See JSON for exact values.",
        "各项贡献分别舍入，精确值见 JSON。",
    ))
    return "\n".join(lines)


def _md_cell(value):
    text = str(value).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    text = text.replace("\r\n", " ").replace("\r", " ").replace("\n", " ")
    return text.replace("|", "&#124;").replace("[", "&#91;").replace("]", "&#93;").replace("`", "&#96;")


def markdown_report(result, lang):
    """Compact Markdown summary sharing formatting and wording with text_report."""
    def tr(en, zh):
        return zh if lang == "zh" else en

    review = result["status"] == "review"
    heading = tr("REVIEW", "需复核") if review else tr("OK", "通过")
    lines = [f"## Denominator Check · {heading} · {_md_cell(result['metric'])}", ""]
    lines.append(f"- {_md_cell(finding(result, lang))}")
    if review:
        lines.append("- " + "；".join(_md_cell(flag_text(code, lang)) for code in result["flags"]))
    lines.extend([
        "",
        f"| {tr('Side', '版本')} | {tr('Displayed', '显示比例')} | {tr('Rounded', '舍入值')} "
        f"| n / d | {tr('Population', '总体')} |",
        "| --- | --- | --- | --- | --- |",
    ])
    for key, label in (("before", tr("Before", "旧版")), ("after", tr("After", "新版"))):
        side = result[key]
        shown = str(side["reported_percent"]) + "%" if side["reported_percent"] is not None else fmt(side["rounded"], side["places"]) + "%"
        rounded = fmt(side["rounded"], side["places"]) + "%"
        lines.append(f"| {_md_cell(label)} | {_md_cell(shown)} | {_md_cell(rounded)} "
                     f"| {side['n']} / {side['d']} | {_md_cell(side['population'])} |")
    lines.extend(["", f"| {tr('Contribution', '贡献项')} | {tr('Change', '百分点')} |", "| --- | --- |"])
    for code in _EFFECTS:
        value = fmt(result["effects"][code], places=6, signed=True)
        lines.append(f"| {_md_cell(effect_text(code, lang))} | {value} |")
    return "\n".join(lines)

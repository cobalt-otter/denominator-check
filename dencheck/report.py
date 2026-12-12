"""A self-contained printable comparison. Only generated numbers enter CSS."""

from fractions import Fraction
from html import escape

from .display import effect_text, finding, flag_text, fmt


_STYLE = """
* { box-sizing: border-box }
body { margin: 0; background: #f5f5f0; color: #182e35;
  font: 16px/1.55 system-ui, sans-serif; font-variant-numeric: tabular-nums }
main { max-width: 980px; margin: auto; padding: 32px clamp(14px,5vw,60px) 48px;
  background: #fff; border-top: 6px solid #15685e; overflow-wrap: anywhere }
header, footer { display: flex; flex-wrap: wrap; align-items: center;
  justify-content: space-between; gap: 8px; color: #48636b; font-size: 14px }
header strong { color: #15685e; letter-spacing: .07em }
h1 { margin: 26px 0 18px; font-size: clamp(28px,4vw,40px); line-height: 1.18 }
h2 { margin: 32px 0 6px; line-height: 1.3; font-size: 21px }
p { margin: 5px 0 14px; color: #48636b; font-size: 14px }
.headline { display: grid; grid-template-columns: repeat(3,1fr); gap: 14px;
  margin: 18px 0 22px }
.headline div { border-top: 1px solid #c0cdca; padding-top: 10px; min-width: 0 }
.headline b { display: block; font-size: clamp(23px,3.3vw,34px); line-height: 1.4 }
.headline small { color: #48636b; font-size: 14px }
aside { background: #eaf6f2; padding: 14px 18px; border-left: 4px solid #15685e }
aside p { color: inherit; margin-bottom: 0 }
.review { background: #fff4e0; border-color: #a04c0e; color: #703603 }
ul { margin: 4px 0 0; padding-left: 1.25em }
table { width: 100%; border-collapse: collapse; font-size: 15px; table-layout: fixed }
th,td { text-align: left; padding: 9px 6px; border-bottom: 1px solid #dce4e2 }
thead th { background: #f1f5f4; color: #365960; font-size: 13px }
tbody th { font-weight: 500 }
h1,tbody th,tbody td { white-space: pre-wrap }
tfoot { font-weight: 700; background: #f1f5f4 }
.num { text-align: right }
.track { height: 20px; background: linear-gradient(to right,
  transparent calc(50% - 1px), #a2b1b1 calc(50% - 1px), #a2b1b1 50%, transparent 50%) }
.track span { display: block; position: relative; top: 4px; height: 12px; background: #11776a }
.track .neg { background: #b55725 }
.effects th { width: 40% }
.effects thead th:nth-child(2) { text-align: center; width: 36% }
.effects .num { width: 24% }
.groups th:first-child { width: 24% }
footer { margin-top: 30px; padding-top: 14px; border-top: 2px solid #c0cdca }
@media (max-width: 600px) {
  main { padding-top: 18px }
  .headline { grid-template-columns: 1fr 1fr }
  .headline div:last-child { grid-column: 1 / -1 }
  th,td { padding: 7px 3px }
  table,thead th { font-size: 12px }
  .effects .num { width: 30% }
  .effects thead th:nth-child(2) { width: 30% }
  .groups th:first-child { width: 20% }
}
@media print {
  body,main { background: white; margin: 0; padding: 0; max-width: none }
  * { print-color-adjust: exact }
  h2,p,thead { break-after: avoid }
  tr,aside,.headline { break-inside: avoid }
}
"""


def _number(value, places=6):
    return escape(fmt(value, places, signed=True))


def _bar(value, limit):
    """Scale both directions against the same absolute maximum."""
    width = float(50 * abs(value) / limit) if limit else 0
    left = 50 - width if value < 0 else 50
    style = f"width:{width:.4f}%;left:{left:.4f}%"
    colour = "neg" if value < 0 else "pos"
    return (f'<div class="track" aria-hidden="true"><span class="{colour}" '
            f'style="{style}"></span></div>')


def _pair(counts):
    return "—" if counts is None else f"{counts[0]:,} / {counts[1]:,}"


def _headline(side, label, tr):
    reported = side["reported_percent"]
    rate = reported if reported is not None else fmt(side["rounded"], side["places"])
    source = tr("reported", "公布值") if reported is not None else tr("calculated", "推算值")
    return (f'<div>{label} · {source}<b>{escape(rate)}%</b>'
            f'<small>{side["n"]:,} / {side["d"]:,}</small></div>')


def _definitions(sides, tr):
    rows = [
        (tr("Population", "分母口径"), "population"),
        (tr("Denominator", "分母列"), "denominator"),
        (tr("Numerator", "分子列"), "numerator"),
        (tr("Group key", "分组列"), "group"),
        (tr("Excluded rows", "未计入行数"), "excluded"),
        (tr("Decimal places", "保留小数位"), "places"),
        (tr("From counts ≈", "按计数计算 ≈"), "raw"),
        (tr("Rounded", "舍入后"), "rounded"),
    ]

    def cell(side, key):
        if key in ("raw", "rounded"):
            places = 7 if key == "raw" else side["places"]
            return escape(fmt(side[key], places)) + "%"
        return escape(str(side[key]))

    return "".join(f'<tr><th scope="row">{title}</th><td>{cell(sides[0], key)}</td>'
                   f'<td>{cell(sides[1], key)}</td></tr>' for title, key in rows)


def render(result, lang):
    """Render trusted field names and escaped contract values, with no scripts."""
    def tr(en, zh):
        return zh if lang == "zh" else en

    title = escape(result["metric"])
    before, after = tr("Before", "旧版"), tr("After", "新版")
    sides = (result["before"], result["after"])
    unit = tr("pp", "百分点")
    delta = result["delta"]
    review = result["status"] == "review"
    if review:
        verdict = tr("Review before comparing the two rates", "直接比较前，请先复核")
        flags = "".join(f"<li>{flag_text(code, lang)}</li>" for code in result["flags"])
        note = f"<ul>{flags}</ul>"
    else:
        verdict = tr("Declared definitions and groups match", "两版声明的口径和分组一致")
        note = ""
    effects = result["effects"]
    limit = max(abs(Fraction(number)) for number in effects.values())
    effect_rows = "".join(
        f'<tr><th scope="row">{effect_text(key, lang)}</th>'
        f'<td>{_bar(Fraction(value), limit)}</td><td class="num">{_number(value)}</td></tr>'
        for key, value in effects.items()
    )
    kinds = {"common": tr("Shared", "共同"), "joined": tr("Added", "新计入"),
             "left": tr("Removed", "不再计入")}
    groups = "".join(
        f'<tr><th scope="row">{escape(row["key"])}</th><td>{kinds[row["kind"]]}</td>'
        f'<td class="num">{_pair(row["before"])}</td><td class="num">{_pair(row["after"])}</td>'
        f'<td class="num">{_number(row["effect"])}</td></tr>'
        for row in result["groups"]
    )
    # The difference between displayed decimals has at most six places.
    displayed = _number(delta["displayed"]).rstrip("0").rstrip(".")
    return f"""<!doctype html>
<html lang="{tr('en', 'zh-CN')}">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title} · Denominator Check</title>
<style>{_STYLE}</style>
</head>
<body><main>
<header><strong>DENOMINATOR CHECK</strong>{tr('Rate comparison', '两版比例核对')}</header>
<h1>{title}</h1>
<div class="headline">
{_headline(sides[0], before, tr)}
{_headline(sides[1], after, tr)}
<div>{tr('Displayed change', '显示值变化')}<b>{displayed} {unit}</b>
<small>{tr('Before rounding', '舍入前')} {_number(delta['raw'])} {unit}</small></div>
</div>
<aside class="{'review' if review else 'ok'}"><strong>{verdict}</strong>{note}<p>{finding(result, lang)}</p></aside>

<h2>{tr('What changed the displayed rate?', '显示的比例为什么变了？')}</h2>
<p>{tr('Contributions add up in percentage points (pp). This arithmetic cannot establish cause.',
       '各项以百分点计，合计为显示值的变化。分解只说明算术关系，不能推断业务原因。')}</p>
<table class="effects">
<thead><tr><th>{tr('Contribution', '影响项')}</th><th>{tr('Decrease ← 0 → Increase', '减少 ← 0 → 增加')}</th>
<th class="num">{unit}</th></tr></thead>
<tbody>{effect_rows}</tbody>
<tfoot><tr><td colspan="2">{tr('Displayed change', '显示值变化')}</td><td class="num">{_number(delta['displayed'])}</td></tr></tfoot>
</table>
<p>{tr('Contributions are rounded independently. The unexplained part is the change in the gap between reported and rounded rates.',
       '各项独立舍入。无法解释的部分是两版公布值与应显示值之差的变化。')}</p>

<h2>{tr('Which groups counted?', '哪些分组计入了比例？')}</h2>
<p>{tr('Each pair is numerator / denominator. A dash means excluded. Group effects sum to the change before rounding.',
       '每格按分子 / 分母列出。横线表示未计入。各组贡献合计为舍入前的变化。')}</p>
<table class="groups"><thead><tr><th>{tr('Group', '分组')}</th><th>{tr('Status', '计入情况')}</th>
<th class="num">{before}</th><th class="num">{after}</th><th class="num">{unit}</th></tr></thead>
<tbody>{groups}</tbody></table>

<h2>{tr('How each rate was calculated', '两版计算口径')}</h2>
<p>{tr('Sum the included counts before dividing. Round half up once. A calculated headline means no published value was supplied.',
       '先分别加总计入的分子和分母，再相除并四舍五入。未提供公布值时，使用推算值。')}</p>
<table><thead><tr><th>{tr('Rule', '项目')}</th><th>{before}</th><th>{after}</th></tr></thead>
<tbody>{_definitions(sides, tr)}</tbody></table>
<footer>{tr('Based on declared rules and summary counts only.', '仅依据声明的规则与汇总计数。')}
<span>{tr('Check group names and counts before sharing.', '分享前请核对分组名称和计数是否适合公开。')}</span></footer>
</main></body></html>
"""

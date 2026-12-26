"""Self-contained SVG forest plot with a shared linear scale."""

import math
from html import escape


def forest_plot(result):
    studies, pooled = result["studies"], result["pooled"]
    rows = [*studies, pooled]
    lo, hi = min(r["lower"] for r in rows), max(r["upper"] for r in rows)
    if result["measure"] == "mean_difference":
        lo, hi = min(lo, 0), max(hi, 0)
    power = 10 ** math.floor(math.log10((hi - lo) / 5))
    step = next(m * power for m in (1, 2, 2.5, 5, 10) if m * power >= (hi - lo) / 5)
    first, last = math.floor(lo / step), math.ceil(hi / step)
    left, right = 305, 795
    summary = 163 + 48 * len(studies)
    height = summary + 136
    ink, subtle, teal, rule = "#182e40", "#486075", "#00786e", "#d4e1e5"
    svg = [
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="{height}" '
            f'viewBox="0 0 1200 {height}" role="img" aria-labelledby="title desc">'
        ),
        '<rect width="100%" height="100%" fill="white"/>',
        '<g font-family="DejaVu Sans, sans-serif">',
    ]

    def clean(value):
        return escape(" ".join("".join(c for c in value if c.isprintable() or c.isspace()).split()))

    def text(x, y, value, size=15, color=ink, anchor="start", bold=False, width=None):
        # Constrain long labels while keeping the entire string in the SVG.
        fit = ""
        if width and len(value) * size * 0.64 > width:
            fit = f' textLength="{width}" lengthAdjust="spacingAndGlyphs"'
        svg.append(
            f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" '
            f'text-anchor="{anchor}" font-weight="{700 if bold else 400}"{fit}>{clean(value)}</text>'
        )

    def line(x1, y1, x2, y2, color=rule, stroke=1):
        svg.append(
            f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="{stroke}"/>'
        )

    def x(value):
        return left + (value / step - first) * (right - left) / (last - first)

    def display(value):
        return f"{value:.3f}" if value == 0 or 0.001 <= abs(value) < 10000 else f"{value:.3g}"

    def interval(row):
        values = [row[k] for k in ("estimate", "lower", "upper")]
        labels = list(map(display, values))
        for digits in range(5, 18):
            if len(set(labels)) == 3:
                break
            labels = [f"{v:.{digits}g}" for v in values]
        return f"{labels[0]}   [{labels[1]}, {labels[2]}]"

    title = f"{result['outcome']} ({result['unit']})"
    svg.insert(
        1,
        f'<title id="title">{clean(title)}</title><desc id="desc">{clean(result["description"])}. '
        f"Pooled estimate and 95% CI {interval(pooled)}. Square area indicates weight.</desc>",
    )
    text(32, 43, title, 26, bold=True, width=990)
    text(1168, 42, f"{len(studies)} studies", 16, teal, "end", True)
    text(32, 75, result["description"], 16, subtle, width=1110)
    line(32, 94, 1168, 94)
    text(32, 120, "Study", 14, subtle, bold=True)
    text(550, 120, "95% confidence interval", 14, subtle, "middle", True)
    text(925, 120, "Weight", 14, subtle, "end", True)
    text(1168, 120, "Estimate [95% CI]", 14, subtle, "end", True)
    line(32, 133, 1168, 133)
    svg.append(f'<rect x="20" y="{summary - 25}" width="1160" height="50" fill="#e6f5f1"/>')
    tick_digits = min(17, max(5, len(str(max(abs(first), abs(last)))) + 2))
    for tick in range(first, last + 1):
        pos = left + (tick - first) * (right - left) / (last - first)
        line(pos, 134, pos, summary + 25, subtle if tick == 0 else rule, 1.6 if tick == 0 else 1)
        text(pos, summary + 51, f"{tick * step:.{tick_digits}g}", 13, subtle, "middle", width=74)
    largest = max(r["weight_percent"] for r in studies)
    for index, row in enumerate(studies):
        y = 158 + index * 48
        text(32, y + 5, row["study_id"], 16, width=250)
        text(925, y + 5, f"{row['weight_percent']:.1f}%", 15, subtle, "end")
        text(1168, y + 5, interval(row), 14, anchor="end", width=218)
        a, b, mid = (x(row[key]) for key in ("lower", "upper", "estimate"))
        line(a, y, b, y, teal, 2)
        for pos in (a, b):
            line(pos, y - 5, pos, y + 5, teal, 1.5)
        side = 21 * math.sqrt(row["weight_percent"] / largest)
        svg.append(
            f'<rect x="{mid - side / 2}" y="{y - side / 2}" width="{side}" height="{side}" fill="{teal}"/>'
        )
    a, b, mid = (x(pooled[key]) for key in ("lower", "upper", "estimate"))
    text(32, summary + 6, "Pooled estimate", 17, bold=True)
    text(1168, summary + 5, interval(pooled), 14, anchor="end", bold=True, width=218)
    svg.append(
        f'<polygon points="{a},{summary} {mid},{summary - 12} {b},{summary} {mid},{summary + 12}" fill="{ink}"/>'
    )
    h = result["heterogeneity"]
    text(
        32,
        summary + 89,
        f"Q({h['df']}) = {h['q']:.4g}    ·    I² = {h['i2_percent']:.1f}%    ·    τ² = {h['tau2']:.4g}",
        15,
        bold=True,
    )
    text(
        1168,
        summary + 89,
        "Square area represents study weight. The diamond shows the pooled 95% CI.",
        14,
        subtle,
        "end",
    )
    note = "Normal 95% intervals" + (
        ". Few studies can make uncertainty appear too small." if len(studies) < 5 else "."
    )
    text(32, summary + 115, note, 13, subtle)
    return "\n".join([*svg, "</g></svg>"])

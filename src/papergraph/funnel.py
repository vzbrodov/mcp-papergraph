"""Funnel plot of unpooled estimates against their standard errors."""

import math
from html import escape


def clean(value):
    return escape(" ".join("".join(c for c in value if c.isprintable() or c.isspace()).split()))


def funnel_plot(result):
    rows, info = result["studies"], result["funnel"]
    center, z = info["center"], info["critical_value"]
    key = len(rows) <= 12
    left, right, top, bottom = 105, 765 if key else 1140, 146, 558
    middle = (right + left) / 2
    maximum = max(r["se"] for r in rows)
    power = 10 ** math.floor(math.log10(maximum))
    ceiling = math.ceil(11 * maximum / power) * power / 10
    radius = max(z * ceiling, max(abs(r["estimate"] - center) for r in rows)) * 1.07
    digits = min(17, max(4, 3 + math.ceil(math.log10(max(1, abs(center) / radius)))))
    ink, gray, teal, grid = "#182e40", "#486075", "#00786e", "#d4e1e5"
    title = f"Funnel plot · {result['outcome']}"
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="700" viewBox="0 0 1200 700" role="img" aria-labelledby="title desc">',
        f'<title id="title">{clean(title)}</title>',
        (
            f'<desc id="desc">{len(rows)} studies. Smaller standard errors appear at the top. '
            f"Fixed-effect reference {center:.5g} with approximate 95% limits.</desc>"
        ),
        '<rect width="1200" height="700" fill="white"/>',
        '<g font-family="DejaVu Sans, sans-serif">',
    ]

    def x(estimate):
        return middle + (estimate - center) / radius * (right - left) / 2

    def y(se):
        return top + se / ceiling * (bottom - top)

    def label(x, y, value, size=14, color=ink, anchor="start", bold=False, limit=80):
        text = value if len(value) <= limit else value[: limit - 1] + "…"
        svg.append(
            f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" text-anchor="{anchor}" '
            f'font-weight="{700 if bold else 400}">{clean(text)}</text>'
        )

    def line(x1, y1, x2, y2, color=grid, dash="none"):
        svg.append(
            f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-dasharray="{dash}"/>'
        )

    label(32, 43, title, 26, bold=True, limit=56)
    label(1168, 42, f"{len(rows)} studies", 16, teal, "end", True)
    label(32, 75, result["description"], 16, gray, limit=98)
    line(32, 94, 1168, 94)
    label(left, 124, "Standard error", 14, gray, bold=True)
    label(right, 124, f"Fixed-effect center  {center:.5g}", 14, gray, "end")
    low, high = x(center - z * ceiling), x(center + z * ceiling)
    svg.append(f'<polygon points="{middle},{top} {low},{bottom} {high},{bottom}" fill="#e6f5f1"/>')
    for i in range(6):
        se = ceiling * i / 5
        line(left, y(se), right, y(se))
        label(left - 14, y(se) + 5, f"{se:.3g}", 13, gray, "end")
    for i in range(-2, 3):
        pos = middle + i * (right - left) / 4
        line(pos, top, pos, bottom, gray if i == 0 else grid, "5 4" if i == 0 else "none")
        label(pos, bottom + 24, f"{center + radius * i / 2:.{digits}g}", 13, gray, "middle")
    for edge in (low, high):
        line(middle, top, edge, bottom, teal, "6 4")
    label(middle, 615, f"Study estimate ({result['unit']})", 15, ink, "middle", True, limit=55)
    if key:
        label(817, 124, "Study", 14, gray, bold=True)
        label(1080, 124, "Estimate", 14, gray, "end", True)
        label(1168, 124, "SE", 14, gray, "end", True)
        line(817, 135, 1168, 135)
    points = [(x(r["estimate"]), y(r["se"])) for r in rows]
    for i, (row, (cx, cy)) in enumerate(zip(rows, points, strict=True), 1):
        name = row["study_id"]
        desc = f"{name} · {row['estimate']:.5g} · SE {row['se']:.5g}"
        spaced = key and all(
            math.hypot(cx - a, cy - b) > 26 for j, (a, b) in enumerate(points, 1) if i != j
        )
        svg.append(
            f'<circle cx="{cx}" cy="{cy}" r="{12 if spaced else 6}" fill="{teal}" '
            f'fill-opacity="0.9" stroke="white" stroke-width="1.5"><title>{clean(desc)}</title></circle>'
        )
        if spaced:
            label(cx, cy + 4, str(i), 11, "white", "middle", True)
        if key:
            ypos = 160 + (i - 1) * 35
            label(817, ypos, str(i), 13, teal, bold=True)
            label(847, ypos, name, 14, limit=17)
            label(1080, ypos, f"{row['estimate']:.4g}", 14, anchor="end")
            label(1168, ypos, f"{row['se']:.3g}", 14, anchor="end")
    line(32, 632, 1168, 632)
    label(32, 658, "Dashed limits show the fixed-effect estimate ± 1.96 standard errors.", 14, gray)
    label(32, 681, "Asymmetry alone cannot establish or rule out publication bias.", 14, gray)
    test = result["egger"]
    if test["status"] == "computed":
        p = f"= {test['p_value']:.4g}" if test["p_value"] >= 1e-12 else "< 1e-12"
        label(1168, 658, f"Egger test · two-sided p {p}", 15, ink, "end", True)
    else:
        label(1168, 658, "Egger test skipped", 15, ink, "end", True)
        label(1168, 681, test["reason"], 13, gray, "end")
    return "\n".join([*svg, "</g></svg>"])

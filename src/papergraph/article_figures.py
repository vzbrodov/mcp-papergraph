"""Editable TikZ figures built entirely from numeric screening and model results."""

from .latex import tex


def number(value):
    """Use scientific notation for small or large effects."""
    mantissa, _, exponent = f"{value:.4g}".partition("e")
    if exponent:
        return f"{mantissa}\\times 10^{{{int(exponent)}}}"
    return mantissa


def ci(row):
    return rf"\({number(row['estimate'])}\;[{number(row['lower'])},\,{number(row['upper'])}]\)"


def picture(lines, caption):
    return "\n".join(
        [
            r"\begin{center}\begin{minipage}{\linewidth}\centering",
            r"\begin{tikzpicture}[x=1cm,y=1cm,font=\sffamily\footnotesize,text=ink]",
            *lines,
            r"\end{tikzpicture}",
            r"\captionof{figure}{" + caption + "}",
            r"\end{minipage}\end{center}",
        ]
    )


def flow(c):
    stages = [
        ("Records identified", "identified", "Duplicates", "duplicates"),
        ("Records screened", "screened", "Excluded at screening", "excluded_screening"),
        ("Reports sought", "sought", "Unretrieved", "not_retrieved"),
        ("Reports assessed", "assessed", "Excluded after full text", "excluded_full_text"),
        ("Included reports", "reports_included", "Included studies", "studies_included"),
    ]
    lines = []
    for i, (title, key, side, other) in enumerate(stages):
        y = -i * 0.96
        for x, name, label, count in [(0, "a", title, c[key]), (7.3, "b", side, c[other])]:
            color = "teal!13" if i == 4 else ("ink!8" if not x else "sand")
            lines.append(
                rf"\node[fill={color},minimum width=6.2cm,minimum height=0.69cm] "
                rf"({name}{i}) at ({x},{y:.2f}) {{{label}\quad\textbf{{{count}}}}};"
            )
        if i:
            lines.append(rf"\draw[->,ink] (a{i - 1}) -- (a{i});")
        lines.append(rf"\draw[->,ink] (a{i}) -- (b{i});")
    return picture(
        lines,
        r"Selection flow adapted from PRISMA 2020 \cite{PRISMA2020}. "
        r"Layout and labels modified under \href{https://creativecommons.org/licenses/by/4.0/}{CC BY 4.0}.",
    )


def forest(result):
    studies = result["studies"]
    summary = result["pooled"]
    rows = [*studies, summary]
    lo = min(r["lower"] for r in rows)
    hi = max(r["upper"] for r in rows)
    if result["measure"] == "mean_difference":
        lo, hi = min(0, lo), max(0, hi)

    def x(value):
        return 1.7 + 7.4 * (value - lo) / (hi - lo)

    largest = max(r["weight_percent"] for r in studies)
    panels = []
    for start in range(0, len(studies), 20):
        part = studies[start : start + 20]
        end = -0.57 * len(part)
        lines = [
            r"\node[anchor=west] at (0,.56) {Study};",
            r"\node at (5.4,.56) {Estimate and 95\% CI};",
            r"\node at (12.15,.56) {Estimate [95\% CI]};",
            rf"\fill[teal!10] (0,{end - 0.26:.3f}) rectangle (15,{end + 0.26:.3f});",
        ]
        for i in range(5):
            value = lo + (hi - lo) * i / 4
            pos = x(value)
            lines.extend(
                [
                    rf"\draw[ink!13] ({pos:.5f},.26) -- ({pos:.5f},{end - 0.3:.3f});",
                    rf"\node at ({pos:.5f},{end - 0.57:.3f}) {{\({number(value)}\)}};",
                ]
            )
        if lo <= 0 <= hi:
            lines.append(rf"\draw[ink,dashed] ({x(0):.5f},.26) -- ({x(0):.5f},{end - 0.3:.3f});")
        for index, row in enumerate([*part, summary]):
            y = -index * 0.57
            a, b, m = [x(row[k]) for k in ("lower", "upper", "estimate")]
            label = str(start + index + 1) if row is not summary else r"\textbf{All}"
            lines.extend(
                [
                    rf"\node[anchor=west] at (0,{y:.3f}) {{{label}}};",
                    rf"\node at (12.15,{y:.3f}) {{{ci(row)}}};",
                ]
            )
            if row is summary:
                lines.append(
                    rf"\fill[ink] ({a:.5f},{y:.3f}) -- ({m:.5f},{y + 0.18:.3f}) -- "
                    rf"({b:.5f},{y:.3f}) -- ({m:.5f},{y - 0.18:.3f}) -- cycle;"
                )
            else:
                d = 0.127 * (row["weight_percent"] / largest) ** 0.5
                lines.extend(
                    [
                        rf"\draw[teal,thick] ({a:.5f},{y:.3f}) -- ({b:.5f},{y:.3f});",
                        rf"\fill[teal] ({m - d:.5f},{y - d:.5f}) rectangle ({m + d:.5f},{y + d:.5f});",
                    ]
                )
        panels.append(
            picture(
                lines,
                "Forest plot in "
                + tex(result["unit"])
                + ". Numbers follow the study table. Square area reflects weight. "
                "The diamond spans the pooled 95\\% confidence interval for all studies.",
            )
        )
    return "\n".join(panels)


def funnel(result):
    studies = result["studies"]
    center = result["funnel"]["center"]
    maximum = 1.1 * max(s["se"] for s in studies)
    edge = result["funnel"]["critical_value"] * maximum
    radius = 1.05 * max(edge, max(abs(s["estimate"] - center) for s in studies))

    def x(value):
        return 6 + 6 * (value - center) / radius

    lines = [
        rf"\fill[teal!8] (6,0) -- ({x(center - edge):.5f},-4.8) -- ({x(center + edge):.5f},-4.8) -- cycle;",
        r"\node[anchor=west] at (0,.35) {Standard error};",
        r"\draw[dashed,ink] (6,0) -- (6,-4.8);",
    ]
    for i in range(5):
        y = -1.2 * i
        lines.extend(
            [
                rf"\draw[ink!17] (0,{y:.3f}) -- (12,{y:.3f});",
                rf"\node[anchor=east] at (0,{y:.3f}) {{\({number(maximum * i / 4)}\)}};",
                rf"\node at ({3 * i},-5.14) {{\({number(center + radius * (i - 2) / 2)}\)}};",
            ]
        )
    for sign in (-1, 1):
        lines.append(rf"\draw[teal,dashed] (6,0) -- ({x(center + sign * edge):.5f},-4.8);")
    for row in studies:
        lines.append(
            rf"\fill[teal,opacity=.8] ({x(row['estimate']):.5f},{-4.8 * row['se'] / maximum:.5f}) circle (2.6pt);"
        )
    return picture(
        lines,
        "Study estimates in "
        + tex(result["unit"])
        + r" against standard error. The dashed limits are the fixed-effect estimate "
        rf"\({number(center)} \pm 1.96\,\mathrm{{SE}}\), assuming a common effect.",
    )

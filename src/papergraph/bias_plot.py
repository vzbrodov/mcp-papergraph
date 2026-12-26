"""A self-contained study-by-domain matrix with explicit text labels."""

from html import escape

COLORS = {
    "low": ("#d7f4e9", "#085942"),
    "some_concerns": ("#fff0cb", "#774704"),
    "high": ("#fce1dd", "#932d25"),
    "unclear": ("#e7e6fc", "#483989"),
    "pending": ("#edf2f6", "#4a6072"),
}


def matrix(result):
    studies, domains = result["studies"], result["domains"]
    col = max(172, 440 // len(studies))
    width, height = 258 + len(studies) * col, 186 + len(domains) * 48
    title = " · ".join(v for v in (result["outcome"], result["timepoint"]) if v)
    rows = {(row["study_id"], row["domain"]): row for row in result["rows"]}

    def clean(value):
        return " ".join("".join(c for c in value if c.isprintable() or c.isspace()).split())

    svg = [
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}" role="img" aria-labelledby="title desc">'
        ),
        f'<title id="title">Risk of bias — {escape(clean(title))}</title>',
        f'<desc id="desc">{escape(clean(result["note"]))}</desc>',
        '<rect width="100%" height="100%" fill="white"/>',
        '<g font-family="DejaVu Sans, sans-serif">',
    ]

    def text(x, y, value, size, limit, color="#18354b", center=False, bold=False):
        label = clean(value)
        display = label if len(label) <= limit else label[: limit - 1].rstrip() + "…"
        svg.append(
            f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" '
            f'font-weight="{700 if bold else 400}" text-anchor="{"middle" if center else "start"}">'
            f"{escape(display)}<title>{escape(label)}</title></text>"
        )

    text(26, 37, "Risk of bias", 24, 24, bold=True)
    text(26, 65, title, 16, (width - 50) // 12, "#486075")
    svg.append(f'<path d="M26 83H{width - 26}" stroke="#d4e1e5"/>')
    text(26, 111, "Domain", 15, 20, bold=True)
    for i, study in enumerate(studies):
        text(238 + col * i + col // 2, 111, study, 15, (col - 15) // 12, center=True, bold=True)
    for j, domain in enumerate(domains):
        y = 126 + j * 48
        text(26, y + 25, domain, 15, 19)
        for i, study in enumerate(studies):
            x = 238 + col * i
            rating = rows[study, domain]["rating"]
            bg, fg = COLORS[rating]
            svg.append(
                f'<rect x="{x + 4}" y="{y}" width="{col - 8}" height="40" rx="6" fill="{bg}"/>'
            )
            text(
                x + col // 2, y + 25, rating.replace("_", " ").capitalize(), 14, 20, fg, True, True
            )
    pending = result["counts"]["pending"]
    text(
        26,
        height - 23,
        f"{len(rows) - pending} of {len(rows)} judgments recorded · No overall score",
        14,
        65,
        "#486075",
    )
    return "\n".join([*svg, "</g></svg>"])

"""Draw a selection flow for a new review based on database records."""

import re

ATTRIBUTION = (
    "Flow adapted from [PRISMA 2020](https://www.prisma-statement.org/prisma-2020-flow-diagram) "
    "by Page et al., [BMJ 2021, 372:n71](https://doi.org/10.1136/bmj.n71), "
    "[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). "
    "PaperGraph adds pending decisions and uses a different layout."
)


def breakdown(counts):
    # Neither diagram accepts formatting or links from a library or a review file.
    rows = []
    for label, n in list(counts.items())[:5]:
        clean = " ".join(re.sub(r"[^\w .,-]", " ", label).split()) or "Other"
        rows.append(f"{clean[:42]} ({n})")
    if len(counts) > 5:
        rows.append(f"Other groups ({sum(list(counts.values())[5:])})")
    return rows


def diagrams(c, reasons, by_source):
    stages = [
        (
            "found",
            [f"Records identified ({c['identified']})", *breakdown(by_source)],
            [f"Duplicates removed ({c['duplicates']})"],
            "awaiting_screening",
            "Waiting for screening",
        ),
        (
            "screened",
            [f"Records screened ({c['screened']})"],
            [
                f"Records excluded ({c['excluded_screening']})",
                *breakdown(reasons["exclude_screening"]),
            ],
            None,
            None,
        ),
        (
            "sought",
            [f"Reports sought ({c['sought']})"],
            [f"Not retrieved ({c['not_retrieved']})"],
            "awaiting_retrieval",
            "Waiting for retrieval",
        ),
        (
            "assessed",
            [f"Full reports assessed ({c['assessed']})"],
            [
                f"Reports excluded ({c['excluded_full_text']})",
                *breakdown(reasons["exclude_full_text"]),
            ],
            "awaiting_decision",
            "Waiting for a decision",
        ),
        (
            "included",
            [
                f"Studies included ({c['studies_included']})",
                f"Reports included ({c['reports_included']})",
            ],
            [],
            None,
            None,
        ),
    ]
    mermaid = [
        "flowchart TD",
        "  %% Adapted from PRISMA 2020 by Page et al. BMJ 2021, 372:n71. CC BY 4.0. Layout and pending counts changed.",
    ]
    dot = [
        "digraph selection {",
        '  graph [bgcolor="white",pad=0.4,nodesep=0.65,ranksep=0.5,fontname="Helvetica",fontsize=11,fontcolor="#415469",label="Study selection  /  Adapted from PRISMA 2020 by Page et al.\\nBMJ 2021, 372:n71  /  CC BY 4.0  /  Layout and pending counts changed"]',
        '  node [shape=box,style="rounded,filled",fontname="Helvetica",fontsize=13,margin="0.26,0.17",width=3.1]',
        '  edge [color="#647C8C",arrowsize=0.7,penwidth=1.3]',
    ]

    def node(key, lines, color, font):
        label = "\\n".join(lines)
        dot.append(
            f'  {key} [label="{label}",color="{color}",fillcolor="{color}",fontcolor="{font}"]'
        )
        caption = "<br/>".join(lines)
        mermaid.append(f'  {key}["{caption}"]')
        mermaid.append(f"  style {key} fill:{color},stroke:{color},color:{font}")

    previous = None
    for key, labels, side, pending, caption in stages:
        color, font = ("#E4EFF6", "#193D57")
        if key == "found":
            color, font = "#193D57", "#FFFFFF"
        if key == "included":
            color, font = "#13685D", "#FFFFFF"
        node(key, labels, color, font)
        if previous:
            mermaid.append(f"  {previous} --> {key}")
            dot.append(f"  {previous} -> {key} [weight=10]")
        if side:
            if pending and c[pending]:
                side.append(f"{caption} ({c[pending]})")
            other = key + "_side"
            node(other, side, "#F8EEE5", "#763B22")
            mermaid.append(f"  {key} --> {other}")
            dot.extend([f"  {{rank=same {key} {other}}}", f"  {key} -> {other}"])
        previous = key
    return {
        "mermaid": "\n".join(mermaid),
        "dot": "\n".join([*dot, "}"]),
        "attribution": ATTRIBUTION,
    }

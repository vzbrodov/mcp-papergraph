"""Candidate locations for human review of PRISMA 2020 reporting items."""

import re

CHECKLIST = "https://www.prisma-statement.org/prisma-2020-checklist"
LICENSE = "https://creativecommons.org/licenses/by/4.0/"

# Adapted from Page et al. (BMJ 2021, doi:10.1136/bmj.n71), CC BY 4.0.
# Each prompt is a reminder for a reviewer. A pattern cannot establish compliance.
ITEMS = [
    ("1", "Identify the systematic review in the title.", r"systematic review"),
    ("2", "Check the abstract against the separate abstract checklist.", r"\{abstract\}"),
    (
        "3",
        "Explain the gap in prior knowledge.",
        r"\{background\}|\{introduction\}|\{rationale\}|previous reviews",
    ),
    (
        "4",
        "State the question and objectives.",
        r"objective|we (?:aimed|compared|sought|investigated)",
    ),
    (
        "5",
        "Define eligibility and how studies were grouped.",
        r"eligibility|inclusion criteria|screening flagged",
    ),
    (
        "6",
        "List sources and the last search date for each.",
        r"recorded search on|last searched|searched (?:on|through|until)",
    ),
    (
        "7",
        "Give reproducible strategies, filters and limits for every source.",
        r"search strateg|search string|recorded search on",
    ),
    (
        "8",
        "Describe screening, reviewer independence and automation.",
        r"reviewer decisions|reviewers.{0,50}screen|independent screening",
    ),
    (
        "9",
        "Describe extraction, reviewers and checks with investigators.",
        r"data (?:collection|extraction)|extracted (?:the )?data|extraction rows",
    ),
    (
        "10a",
        "Define outcomes and rules for choosing among available results.",
        r"outcome|time point was",
    ),
    (
        "10b",
        "Define other variables and assumptions for unclear data.",
        r"other variables|covariates|missing (?:data|values)",
    ),
    (
        "11",
        "Explain bias assessment tools, reviewers and independence.",
        r"assess.{0,40}risk of bias|RoB 2|ROBINS-I",
    ),
    (
        "12",
        "Specify the effect measure for each outcome.",
        r"mean difference|pooled means|additive estimate|effect measure",
    ),
    (
        "13a",
        "Explain which studies contributed to each synthesis and why.",
        r"eligible for (?:the |each )?synthesis|criteria for pooling",
    ),
    (
        "13b",
        "Explain conversions, imputations and missing summaries.",
        r"imput(?:ed|ation)|converted|data preparation",
    ),
    (
        "13c",
        "Describe tabulation and graphical methods.",
        r"forest plot|tabulated|graphical methods",
    ),
    (
        "13d",
        "Justify models and describe heterogeneity methods and software.",
        r"(?:fixed|random)[ -]effects? model|inverse-variance",
    ),
    (
        "13e",
        "Explain any exploration of heterogeneity.",
        r"subgroup analys|meta-regression|explor.{0,30}heterogeneity",
    ),
    (
        "13f",
        "Describe how robustness was tested.",
        r"omitting each study|leave-one-out|sensitivity analys",
    ),
    (
        "14",
        "Explain checks for missing results and selective reporting.",
        r"Egger['’]s|reporting bias assessment|funnel plot",
    ),
    (
        "15",
        "Explain the approach to rating certainty.",
        r"used GRADE|assess.{0,35}certainty|certainty assessment",
    ),
    (
        "16a",
        "Trace the selection counts from search to inclusion.",
        r"records identified|selection flow|records, \d+ reports",
    ),
    (
        "16b",
        "Cite plausible near-misses and explain each exclusion.",
        r"excluded.{0,90}\\cite|\\cite.{0,90}excluded",
    ),
    ("17", "Cite and describe each included study.", r"study characteristics|study and source"),
    (
        "18",
        "Report bias judgements for each study.",
        r"(?:low|high|unclear|serious) risk of bias|bias judg",
    ),
    (
        "19",
        "Give study summaries, estimates and uncertainty by outcome.",
        r"estimate .{0,12}95|forest plot|study results",
    ),
    (
        "20a",
        "Summarize characteristics and bias for each pooled set.",
        r"contributing studies|bias among|characteristics of (?:the )?studies",
    ),
    (
        "20b",
        "Check pooled effects, precision, direction and heterogeneity.",
        r"pooled estimate|the synthesis of \d+ studies",
    ),
    (
        "20c",
        "Report results from exploring heterogeneity.",
        r"subgroup differences|meta-regression (?:showed|found)|interaction test",
    ),
    (
        "20d",
        "Report the sensitivity results.",
        r"estimates ranged|leave-one-out estimates|sensitivity analyses (?:showed|found)",
    ),
    (
        "21",
        "Report judgements on missing results by synthesis.",
        r"intercept was|risk of reporting bias|evidence of publication bias",
    ),
    (
        "22",
        "Report certainty for each outcome.",
        r"(?:low|moderate|high)[ -]certainty|certainty was",
    ),
    (
        "23a",
        "Interpret results in light of other evidence.",
        r"\{discussion|consistent with|previous findings",
    ),
    (
        "23b",
        "Discuss limitations of the included evidence.",
        r"limitations of (?:the )?evidence|assumes independent studies|study limitations",
    ),
    (
        "23c",
        "Discuss limitations of the review process.",
        r"review limitations|limitations of (?:our|the|this) review|search was limited",
    ),
    (
        "23d",
        "Discuss implications and future work.",
        r"implications|future (?:studies|research|work)",
    ),
    (
        "24a",
        "Give registry and identifier or state that registration was absent.",
        r"PROSPERO|registr(?:ation|y)|registered",
    ),
    ("24b", "Link the protocol or state that none was prepared.", r"\bprotocol\b"),
    (
        "24c",
        "Explain deviations from registration or protocol.",
        r"amendment|protocol changes|deviat.{0,40}protocol",
    ),
    (
        "25",
        "Identify support and the roles of funders.",
        r"\bfund(?:ing|ed|ers?)\b|financial support|sponsors?",
    ),
    (
        "26",
        "Disclose author interests.",
        r"competing interests?|conflicts? of interest|disclosures?",
    ),
    (
        "27",
        "Locate shared data, extraction forms, code and other materials.",
        r"(?:data|code|materials) availability|availability of (?:data|code)|data and code|repository",
    ),
]


def locate(body, title):
    rows = []
    for item, prompt, pattern in ITEMS:
        source = title if item == "1" else body
        match = re.search(pattern, source, re.IGNORECASE)
        rows.append(
            {
                "item": item,
                "prompt": prompt,
                "status": "candidate" if match else "not_located",
                "line": source.count("\n", 0, match.start()) + 1 if match else None,
            }
        )
    return rows

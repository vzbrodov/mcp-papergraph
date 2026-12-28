"""Inverse-variance synthesis of independent estimates on a common additive scale."""

import csv
import io
import math
import re
from collections import defaultdict
from statistics import NormalDist
from typing import Annotated, Literal

from pydantic import Field, model_validator

from .extraction import COLUMNS
from .forest import forest_plot
from .literature import plain
from .screening import Input, Name, canonical, cell

Z = NormalDist().inv_cdf(0.975)
Number = Annotated[float, Field(strict=True, allow_inf_nan=False, ge=-1e40, le=1e40)]
Scale = Annotated[float, Field(strict=True, ge=1e-40, le=1e40)]
Count = Annotated[int, Field(strict=True, ge=2, le=10**12)]


class Arm(Input):
    n: Count
    mean: Number
    sd: Scale

    @property
    def variance(self):
        return self.sd**2 / self.n


class Mean(Arm):
    study_id: Name


class Difference(Input):
    study_id: Name
    first: Arm
    second: Arm


class Estimate(Input):
    study_id: Name
    estimate: Number
    se: Scale


class Analysis(Input):
    outcome: Name
    unit: Name
    measure: Literal["mean", "mean_difference", "estimate"]
    model: Literal["fixed", "random"]
    groups: list[Name] = Field(default_factory=list, max_length=2)
    timepoint: Name | None = None
    studies: list[Mean | Difference | Estimate] | None = Field(
        default=None, min_length=2, max_length=100
    )

    @model_validator(mode="after")
    def consistent(self):
        required = {"mean_difference": 2, "estimate": 0}.get(self.measure)
        if (required is not None and len(self.groups) != required) or (
            self.measure == "mean" and len(self.groups) > 1
        ):
            raise ValueError(
                "Specify two ordered groups for a difference, at most one for a mean, and none for estimates."
            )
        if len({s.casefold() for s in self.groups}) != len(self.groups):
            raise ValueError("Use distinct names for the two independent groups.")
        kind = {"mean": Mean, "mean_difference": Difference, "estimate": Estimate}[self.measure]
        if self.studies and not all(isinstance(study, kind) for study in self.studies):
            raise ValueError("Use one study input format matching the selected measure.")
        return self


def link_reports(report_ids, selected, result):
    by_study = defaultdict(list)
    for row in selected:
        by_study[row["study_id"]].append(row["paper_id"])
    if report_ids.keys() - {s["study_id"] for s in result["studies"]}:
        raise ValueError("Give report_ids only for studies in the analysis.")
    links = {}
    for study in result["studies"]:
        name = study["study_id"]
        choices = by_study[name]
        if not choices:
            raise ValueError(f"No included report for study {name}.")
        source = study.get("source", {}).get("paper_id")
        if name in report_ids:
            chosen = canonical(report_ids[name])
            if source and source != chosen:
                raise ValueError(f"The report for {name} conflicts with the extraction CSV.")
            source = chosen
        if not source and len(choices) > 1:
            raise ValueError(f"Choose the report for {name} in report_ids.")
        if source and source not in choices:
            raise ValueError(f"Use an included report belonging to study {name}.")
        links[name] = source or choices[0]
    return links


def accepted_studies(plan, text):
    if plan.measure == "estimate":
        raise ValueError("Enter precomputed estimates and standard errors in studies.")
    groups = plan.groups or [""]
    data = defaultdict(lambda: defaultdict(dict))
    sources = {}
    papers = {}
    files = {}
    times = set()
    sampling_units = set()
    reader = csv.DictReader(io.StringIO(text.removeprefix("\ufeff")), strict=True)
    if reader.fieldnames != list(COLUMNS):
        raise ValueError("Use the original papergraph-extract CSV header.")
    for row in reader:
        if (
            None in row
            or None in row.values()
            or row["decision"] not in {"accept", "reject", "pending"}
        ):
            raise ValueError("Check the extraction CSV columns and decisions.")
        if row["decision"] != "accept":
            continue
        if row["field"] == "sample_size":
            name = "n"
        elif row["field"] == "statistic" and row["measure"] in {"mean", "sd", "standard deviation"}:
            name = "mean" if row["measure"] == "mean" else "sd"
        else:
            continue
        if not row["outcome"]:
            raise ValueError("Label the outcome on each accepted sample size, mean and SD.")
        if row["outcome"] != cell(plan.outcome):
            continue
        if plan.timepoint is not None and row["timepoint"] != cell(plan.timepoint):
            continue
        times.add(row["timepoint"])
        study = row["study_id"].removeprefix("'").strip()
        group = row["group"].removeprefix("'")
        if not study.strip() or group not in groups:
            raise ValueError("Check study_id and group labels on all selected rows.")
        paper = canonical(row["paper_id"])
        if not row["file"].strip() or not all(
            re.fullmatch(r"[1-9][0-9]*", row[k]) for k in ("row", "page")
        ):
            raise ValueError("Keep the original file, page and row for each extracted value.")
        if (
            papers.setdefault(paper, study) != study
            or files.setdefault(row["file"], study) != study
        ):
            raise ValueError("One report cannot supply multiple independent study IDs.")
        source = sources.setdefault(study, {"paper_id": paper, "file": row["file"], "rows": []})
        if source["paper_id"] != paper or source["file"] != row["file"]:
            raise ValueError("Select one report per study_id to avoid double counting.")
        target = data[study][group]
        if name in target:
            raise ValueError(f"More than one {name} for {study}. Select one estimate per group.")
        if name == "n":
            if not re.fullmatch(r"[1-9][0-9]{0,12}", row["value"]):
                raise ValueError("Use integer sample sizes.")
            target[name] = int(row["value"])
            if row["unit"]:
                sampling_units.add(row["unit"].casefold())
        else:
            if row["unit"] != cell(plan.unit) or row["operator"] != "=":
                raise ValueError(
                    "Use exact values with the same explicit unit for every mean and SD."
                )
            target[name] = float(row["value"])
        source["rows"].append(
            {"row": int(row["row"]), "page": int(row["page"]), "field": name, "group": group}
        )
    if len(times) > 1:
        raise ValueError("Select a single timepoint. Do not combine different follow-ups.")
    if len(sampling_units) > 1:
        raise ValueError("Check the sampling units. Do not combine different types of counts.")
    studies = []
    for study, values in data.items():
        if any(set(values[g]) != {"n", "mean", "sd"} for g in groups):
            raise ValueError(f"Supply one accepted sample size, mean and SD per group for {study}.")
        if plan.measure == "mean":
            studies.append(Mean(study_id=study, **values[groups[0]]))
        else:
            studies.append(
                Difference(study_id=study, first=values[groups[0]], second=values[groups[1]])
            )
    return studies, sources, next(iter(times), "").removeprefix("'")


def effect(study):
    if isinstance(study, Mean):
        return study.mean, study.variance
    if isinstance(study, Difference):
        return study.first.mean - study.second.mean, study.first.variance + study.second.variance
    return study.estimate, study.se**2


def weighted(effects, tau2):
    weights = [1 / (variance + tau2) for _, variance in effects]
    total = math.fsum(weights)
    # Center first so that a large common baseline does not inflate Q.
    anchor = effects[weights.index(max(weights))][0]
    centered = [y - anchor for y, _ in effects]
    delta = math.fsum(w * y for w, y in zip(weights, centered, strict=True)) / total
    q = math.fsum(w * (y - delta) ** 2 for w, y in zip(weights, centered, strict=True))
    return anchor + delta, 1 / total, q, [100 * w / total for w in weights]


def paule_mandel(effects, q):
    """Solve Q(tau²) = k - 1. The unweighted sample variance bounds the root."""
    df = len(effects) - 1
    if q <= df:
        return 0.0
    center = math.fsum(y for y, _ in effects) / len(effects)
    low, high = 0.0, math.fsum((y - center) ** 2 for y, _ in effects) / df
    for _ in range(640):
        mid = (low + high) / 2
        if weighted(effects, mid)[2] > df:
            low = mid
        else:
            high = mid
        if high - low <= 1e-13 * high:
            return high
    raise ValueError("Unable to estimate between-study variance. Check the scale of the inputs.")


def chi_square_tail(q, df):
    """Upper gamma recurrence for integer degrees of freedom (DLMF 8.4 and 8.8)."""
    x = q / 2
    if not x:
        return 1.0
    a = 0.5 if df % 2 else 1.0
    tail = math.erfc(math.sqrt(x)) if df % 2 else math.exp(-x)
    while a < df / 2:
        tail += math.exp(a * math.log(x) - x - math.lgamma(a + 1))
        a += 1
    return min(1.0, tail)


def interval(value, variance):
    se = math.sqrt(variance)
    lower, upper = value - Z * se, value + Z * se
    if not lower < value < upper:
        raise ValueError("Insufficient numeric precision for this interval. Rescale the estimates.")
    return {"estimate": value, "se": se, "lower": lower, "upper": upper}


def csv_table(result):
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(
        [
            "type",
            "study_id",
            "estimate",
            "se",
            "lower_95",
            "upper_95",
            "weight_percent",
            "unit",
            "outcome",
            "measure",
            "model",
            "groups",
            "timepoint",
            "paper_id",
            "pages",
        ]
    )
    for row in [*result["studies"], result["pooled"]]:
        source = row.get("source", {})
        pages = sorted({item["page"] for item in source.get("rows", [])})
        writer.writerow(
            [
                "study" if "study_id" in row else "pooled",
                cell(row.get("study_id")),
                row["estimate"],
                row["se"],
                row["lower"],
                row["upper"],
                row.get("weight_percent", ""),
                cell(result["unit"]),
                cell(result["outcome"]),
                result["measure"],
                result["model"],
                cell(" − ".join(result["groups"])),
                cell(result["timepoint"]),
                cell(source.get("paper_id")),
                ", ".join(map(str, pages)),
            ]
        )
    return output.getvalue()


def markdown(result):
    h, pooled = result["heterogeneity"], result["pooled"]
    p_value = f"= {h['p_value']:.4g}" if h["p_value"] >= 1e-12 else "&lt; 1e-12"
    lines = [
        "# " + plain(result["outcome"]),
        "",
        plain(result["description"]),
        "",
        (
            f"**Pooled estimate {pooled['estimate']:.5g} {plain(result['unit'])}** "
            f"(95% CI {pooled['lower']:.5g} to {pooled['upper']:.5g})."
        ),
        "",
        (
            f"Cochran’s Q = {h['q']:.5g} on {h['df']} df, p {p_value}. "
            f"I² = {h['i2_percent']:.2f}%. Paule–Mandel τ² = {h['tau2']:.5g}."
        ),
        "",
        "| Study | Estimate | 95% CI | Weight | Source |",
        "| --- | ---: | ---: | ---: | --- |",
    ]
    for row in result["studies"]:
        source = "Direct input"
        if ref := row.get("source"):
            pages = sorted({r["page"] for r in ref["rows"]})
            source = plain(ref["paper_id"]) + " · PDF pp. " + ", ".join(map(str, pages))
        lines.append(
            f"| {plain(row['study_id'])} | {row['estimate']:.5g} | "
            f"{row['lower']:.5g} to {row['upper']:.5g} | {row['weight_percent']:.2f}% | {source} |"
        )
    lines += [""] + ["- " + s for s in result["warnings"]]
    return "\n".join(lines)


def pool(effects, model):
    """Fit the requested model, estimating heterogeneity afresh for this set."""
    fixed = weighted(effects, 0)
    q = fixed[2]
    df = len(effects) - 1
    tau2 = paule_mandel(effects, q)
    estimate, variance, _, weights = weighted(effects, tau2) if model == "random" else fixed
    heterogeneity = {
        "q": q,
        "df": df,
        "p_value": chi_square_tail(q, df),
        "i2_percent": 100 * max(0, 1 - df / q) if q else 0.0,
        "tau2": tau2,
        "estimator": "Paule-Mandel",
    }
    return interval(estimate, variance), heterogeneity, weights


def fit(plan: Analysis, accepted_csv: str | None = None):
    if (plan.studies is None) == (accepted_csv is None):
        raise ValueError("Provide either studies or the extraction CSV.")
    studies, sources, timepoint = plan.studies, {}, plan.timepoint
    if accepted_csv is not None:
        try:
            studies, sources, timepoint = accepted_studies(plan, accepted_csv)
        except csv.Error:
            raise ValueError("Check the quotes and separators in the extraction CSV.") from None
    if not 2 <= len(studies) <= 100:
        raise ValueError("Use 2 to 100 independent studies for one outcome and timepoint.")
    if len({s.study_id.casefold() for s in studies}) != len(studies):
        raise ValueError("Use each independent study_id only once.")
    effects = [effect(study) for study in studies]
    pooled, heterogeneity, weights = pool(effects, plan.model)
    random = plan.model == "random"
    rows = []
    for study, (value, var), weight in zip(studies, effects, weights, strict=True):
        row = {
            "study_id": study.study_id,
            "weight_percent": weight,
            **interval(value, var),
            "input": study.model_dump(exclude={"study_id"}),
        }
        if study.study_id in sources:
            row["source"] = sources[study.study_id]
        rows.append(row)
    warnings = [
        "Check independence, outcome definitions, units and direction before interpretation.",
        "Normal 95% intervals ignore uncertainty in the estimated between-study variance."
        if random
        else "Fixed-effect weights assume a common effect. The reported τ² is diagnostic only.",
    ]
    if len(studies) < 5:
        warnings.append("Few studies. Heterogeneity is uncertain and intervals may be too narrow.")
    model = "Random effects (Paule–Mandel)" if random else "Fixed effect"
    measure = {
        "mean": "Mean",
        "mean_difference": "Mean difference",
        "estimate": "Additive estimate",
    }[plan.measure]
    description = " · ".join(filter(None, [measure, " − ".join(plan.groups), timepoint, model]))
    result = {
        **plan.model_dump(exclude={"studies"}),
        "timepoint": timepoint or None,
        "description": description,
        "k": len(studies),
        "studies": rows,
        "pooled": pooled,
        "heterogeneity": heterogeneity,
        "warnings": warnings,
    }
    return result, effects


def analyze(plan: Analysis, accepted_csv: str | None = None) -> dict:
    result, _ = fit(plan, accepted_csv)
    return result | {
        "csv": csv_table(result),
        "markdown": markdown(result),
        "svg": forest_plot(result),
    }

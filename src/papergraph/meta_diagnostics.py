"""Leave-one-out refits and exploratory checks for small-study effects."""

import csv
import io
import math

from .funnel import funnel_plot
from .literature import plain
from .meta_analysis import Analysis, Z, fit, pool, weighted
from .screening import cell

CAUTION = (
    "Funnel asymmetry can reflect selective reporting, heterogeneity, study design or chance. "
    "These checks cannot establish or rule out publication bias."
)


def student_p(t, df):
    """Two-sided Student probability via the regularized beta integral (DLMF 8.17.8)."""
    if t == 0:
        return 1.0
    # Use symmetry near zero. The positive-term series then converges rapidly for df <= 98.
    a, b = df / 2, 0.5
    x = df / (df + t * t)
    complement = abs(t) < 1
    if complement:
        x, a, b = t * t / (df + t * t), b, a
    if x == 0:
        return float(complement)
    log_beta = math.lgamma(a) + math.lgamma(b) - math.lgamma(a + b)
    factor = math.exp(a * math.log(x) + b * math.log1p(-x) - log_beta) / a
    series = term = 1.0
    for i in range(5000):
        term *= x * (a + b + i) / (a + 1 + i)
        series += term
        if term < series * (1 - x) * 1e-15:
            tail = factor * series
            return 1 - tail if complement else tail
    raise ValueError("Could not compute the Student probability.")


def egger(studies):
    """Classical Egger intercept, using the residual variance of the fitted regression."""
    k = len(studies)
    if k < 10:
        return {"status": "skipped", "reason": "Fewer than 10 studies. The test has low power."}
    errors = [s["se"] for s in studies]
    if max(errors) < 1.1 * min(errors):
        return {
            "status": "skipped",
            "reason": "Standard errors are too similar (max/min below 1.10).",
        }
    # Scale precision and subtract a common effect before standardizing. Both operations
    # leave the intercept unchanged and protect it from large common baselines.
    anchor = min(studies, key=lambda r: r["se"])["estimate"]
    scale = min(errors)
    x = [scale / se for se in errors]
    y = [(s["estimate"] - anchor) / s["se"] for s in studies]
    mx, my = math.fsum(x) / k, math.fsum(y) / k
    xx = math.fsum((v - mx) ** 2 for v in x)
    xy = math.fsum((v - mx) * (w - my) for v, w in zip(x, y, strict=True))
    slope = xy / xx
    intercept = my - slope * mx
    rss = math.fsum(((w - my) - slope * (v - mx)) ** 2 for v, w in zip(x, y, strict=True))
    if rss <= 1e-26 * math.fsum(w * w for w in y):
        return {"status": "skipped", "reason": "No reliable residual variation for the regression."}
    df = k - 2
    se = math.sqrt(rss / df * (1 / k + mx * mx / xx))
    t = intercept / se
    return {
        "status": "computed",
        "intercept": intercept,
        "se": se,
        "t": t,
        "df": df,
        "p_value": student_p(t, df),
    }


def leave_one_out(result, effects):
    if len(effects) < 3:
        return []
    baseline = result["pooled"]
    rows = []
    for index, study in enumerate(result["studies"]):
        pooled, h, _ = pool(effects[:index] + effects[index + 1 :], result["model"])
        rows.append(
            {
                "omitted": study["study_id"],
                "k": len(effects) - 1,
                **pooled,
                "change": pooled["estimate"] - baseline["estimate"],
                "i2_percent": h["i2_percent"],
                "tau2": h["tau2"],
                "sign_reversed": pooled["estimate"] * baseline["estimate"] < 0,
                "includes_zero": pooled["lower"] <= 0 <= pooled["upper"],
            }
        )
    return rows


def sensitivity_csv(result):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    fields = [
        "k",
        "estimate",
        "se",
        "lower",
        "upper",
        "change",
        "i2_percent",
        "tau2",
        "sign_reversed",
        "includes_zero",
    ]
    writer.writerow(["omitted", *fields, "outcome", "unit", "model"])
    for row in result["leave_one_out"]:
        writer.writerow(
            [
                cell(row["omitted"]),
                *(row[name] for name in fields),
                cell(result["outcome"]),
                cell(result["unit"]),
                result["model"],
            ]
        )
    return stream.getvalue()


def markdown(result):
    pooled, unit = result["pooled"], plain(result["unit"])
    lines = [
        "# Sensitivity analysis · " + plain(result["outcome"]),
        "",
        plain(result["description"]),
        "",
        (
            f"All {result['k']} studies give **{pooled['estimate']:.5g} {unit}** "
            f"(95% CI {pooled['lower']:.5g} to {pooled['upper']:.5g})."
        ),
        "",
        "## Leave one study out",
        "",
    ]
    if rows := result["leave_one_out"]:
        summary = result["sensitivity"]
        largest = "No omission changed the pooled estimate."
        if summary["most_influential"]:
            names = ", ".join(map(plain, summary["most_influential"]))
            largest = f"Largest absolute change — {summary['max_abs_change']:.5g} {unit} when omitting {names}."
        lines.extend(
            [
                f"Estimates range from {summary['minimum']:.5g} to {summary['maximum']:.5g} {unit}.",
                largest,
                f"Sign reversals — {summary['sign_reversals']}. Intervals containing zero — {summary['intervals_including_zero']} of {len(rows)}.",
                "",
                "Change is the new estimate minus the full estimate. Each row refits the same model.",
                "",
                "| Omitted study | Estimate | 95% CI | Change | I² | τ² |",
                "| --- | ---: | ---: | ---: | ---: | ---: |",
            ]
        )
        for row in rows:
            lines.append(
                f"| {plain(row['omitted'])} | {row['estimate']:.5g} | "
                f"{row['lower']:.5g} to {row['upper']:.5g} | {row['change']:+.4g} | "
                f"{row['i2_percent']:.1f}% | {row['tau2']:.4g} |"
            )
    else:
        lines.append(result["sensitivity"]["reason"])
    lines.extend(
        [
            "",
            "## Funnel plot and small-study effects",
            "",
            (
                f"The funnel is centered on the fixed-effect estimate of {result['funnel']['center']:.5g} {unit}. "
                "Its 95% limits assume a common effect."
            ),
            "",
        ]
    )
    test = result["egger"]
    if test["status"] == "computed":
        p = f"= {test['p_value']:.4g}" if test["p_value"] >= 1e-12 else "&lt; 1e-12"
        lines.append(
            f"Egger intercept = {test['intercept']:.5g} (SE {test['se']:.4g}), "
            f"t({test['df']}) = {test['t']:.4g}, two-sided p {p}."
        )
    else:
        lines.append("Egger test skipped. " + test["reason"])
    lines.extend(["", *["- " + w for w in result["warnings"]]])
    return "\n".join(lines)


def diagnose(plan: Analysis, accepted_csv: str | None = None) -> dict:
    result, effects = fit(plan, accepted_csv)
    rows = leave_one_out(result, effects)
    if rows:
        largest = max(abs(r["change"]) for r in rows)
        summary = {
            "status": "computed",
            "minimum": min(r["estimate"] for r in rows),
            "maximum": max(r["estimate"] for r in rows),
            "max_abs_change": largest,
            "sign_reversals": sum(r["sign_reversed"] for r in rows),
            "intervals_including_zero": sum(r["includes_zero"] for r in rows),
            "most_influential": [
                r["omitted"] for r in rows if largest and math.isclose(abs(r["change"]), largest)
            ],
        }
    else:
        summary = {
            "status": "skipped",
            "reason": "At least three studies are needed to leave two for pooling.",
        }
    center = weighted(effects, 0)[0]
    result.update(
        leave_one_out=rows,
        sensitivity=summary,
        egger=egger(result["studies"]),
        funnel={"center": center, "model": "fixed", "critical_value": Z},
    )
    result["warnings"].extend(
        [
            CAUTION,
            "Check study protocols, registries and missing outcomes before judging reporting bias.",
            "Influence alone does not justify removing a study.",
        ]
    )
    if plan.measure == "estimate":
        result["warnings"].append(
            "Check the effect scale. An association with its own SE can create spurious asymmetry."
        )
    return result | {
        "markdown": markdown(result),
        "csv": sensitivity_csv(result),
        "svg": funnel_plot(result),
    }

import csv
import io
import json
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree

from mcp import Client

from papergraph.extraction import export
from papergraph.meta_analysis import Analysis, analyze, chi_square_tail
from papergraph.server import server

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
DEMO = EXAMPLES / "meta" / "analysis.json"
CONFIG = json.loads(DEMO.read_text())
BASE = {"measure": "mean", "outcome": "Cooling", "unit": "K", "model": "fixed"}
DIRECT = [
    {"study_id": "A", "estimate": 2, "se": 1},
    {"study_id": "B", "estimate": 6, "se": 2},
]


def estimates(studies, model="fixed"):
    return analyze(Analysis(**(BASE | {"measure": "estimate", "studies": studies, "model": model})))


def extracted(groups=("",)):
    rows = []
    for i in (1, 2):
        for j, group in enumerate(groups):
            for measure, value in [("", 16), ("mean", 3 * i + j), ("sd", 2)]:
                rows.append(
                    {
                        "row": len(rows) + 1,
                        "paper_id": f"W{i}",
                        "study_id": f"Study {i}",
                        "file": f"{i}.pdf",
                        "page": 2 if measure else 1,
                        "field": "statistic" if measure else "sample_size",
                        "unit": "K" if measure else "nights",
                        "operator": "=" if measure else "",
                        "measure": measure,
                        "value": str(value),
                        "decision": "accept",
                        "timepoint": "Summer",
                        "group": group,
                        "outcome": "Cooling",
                    }
                )
    return rows


class MetaAnalysis(unittest.TestCase):
    def test_fixed_and_heterogeneity(self):
        result = estimates(DIRECT)
        self.assertAlmostEqual(result["pooled"]["estimate"], 2.8)
        self.assertAlmostEqual(result["pooled"]["se"], math.sqrt(0.8))
        self.assertAlmostEqual(result["pooled"]["lower"], 2.8 - 1.95996398454 * math.sqrt(0.8))
        self.assertEqual([r["weight_percent"] for r in result["studies"]], [80, 20])
        h = result["heterogeneity"]
        self.assertAlmostEqual(h["q"], 3.2)
        self.assertAlmostEqual(h["i2_percent"], 68.75)
        self.assertAlmostEqual(h["tau2"], 5.5)
        self.assertIn("Few studies", result["markdown"])

    def test_random_effect_two_study_closed_form(self):
        result = estimates(DIRECT, "random")
        self.assertAlmostEqual(result["pooled"]["estimate"], 3.625)
        self.assertAlmostEqual(result["pooled"]["se"] ** 2, 6.5 * 9.5 / 16)
        self.assertAlmostEqual(result["studies"][0]["weight_percent"], 59.375)
        self.assertAlmostEqual(sum(s["weight_percent"] for s in result["studies"]), 100)

    def test_equal_estimates_and_zero_boundary(self):
        for effect in (2, 3):
            studies = [DIRECT[0], DIRECT[1] | {"estimate": effect}]
            result = estimates(studies, "random")
            self.assertEqual(result["heterogeneity"]["tau2"], 0)
            self.assertEqual(result["heterogeneity"]["i2_percent"], 0)
            self.assertEqual(estimates(studies)["pooled"], result["pooled"])
            if effect == 2:
                self.assertEqual(result["heterogeneity"]["p_value"], 1)

    def test_chi_square_reference_quantiles(self):
        for df, cut in [
            (1, 3.841458820694),
            (2, 5.991464547108),
            (5, 11.070497693516),
            (10, 18.307038053275),
            (99, 123.22522145336),
        ]:
            self.assertAlmostEqual(chi_square_tail(cut, df), 0.05, places=9)
        self.assertEqual(chi_square_tail(1e9, 5), 0)

    def test_reference_example(self):
        # Independent 56-digit decimal calculation with Newton updates for tau².
        result = analyze(Analysis(**CONFIG))
        self.assertAlmostEqual(result["heterogeneity"]["tau2"], 0.08430724504492359, places=12)
        self.assertAlmostEqual(result["heterogeneity"]["q"], 13.979393415739155, places=12)
        self.assertAlmostEqual(result["pooled"]["estimate"], -0.4887214415131612, places=12)
        self.assertAlmostEqual(result["pooled"]["se"], 0.1486208514259682, places=12)
        fixed = analyze(Analysis(**(CONFIG | {"model": "fixed"})))
        self.assertAlmostEqual(fixed["pooled"]["estimate"], -0.561263335362584, places=12)
        self.assertAlmostEqual(fixed["pooled"]["se"], 0.08173901366748308, places=12)
        self.assertAlmostEqual(result["studies"][0]["se"] ** 2, 1 / 36 + 0.8**2 / 40)
        self.assertEqual(result["markdown"] + "\n", DEMO.with_name("report.md").read_text())
        root = ElementTree.fromstring(result["svg"])
        self.assertEqual(len(root.findall(".//{*}polygon")), 1)
        self.assertEqual(len(root.findall(".//{*}rect")), 8)
        self.assertIn("Cloudy − Clear", result["svg"])

    def test_csv_group_order_and_page_trace(self):
        plan = Analysis(**(BASE | {"measure": "mean_difference", "groups": ["G1", "G2"]}))
        rows = extracted(plan.groups)
        result = analyze(plan, export(reversed(rows)))
        self.assertAlmostEqual(result["pooled"]["estimate"], -1)
        self.assertAlmostEqual(result["pooled"]["se"], 0.5)
        self.assertEqual(result["timepoint"], "Summer")
        self.assertEqual(len(result["studies"][0]["source"]["rows"]), 6)
        table = list(csv.DictReader(io.StringIO(result["csv"])))
        self.assertEqual(table[0]["paper_id"], "W2")
        self.assertEqual(table[0]["pages"], "1, 2")
        self.assertEqual(table[-1]["type"], "pooled")
        self.assertEqual(
            analyze(plan.model_copy(update={"groups": ["G2", "G1"]}), export(rows))["pooled"][
                "estimate"
            ],
            1,
        )

    def test_csv_means_and_filters(self):
        rows = extracted()
        rows += [rows[0] | {"decision": status} for status in ("reject", "pending")]
        rows += [rows[1] | {"outcome": "Other"}, rows[2] | {"timepoint": "Winter"}]
        plan = Analysis(**BASE, timepoint="Summer")
        result = analyze(plan, "\ufeff" + export(rows))
        self.assertEqual(result["k"], 2)
        self.assertAlmostEqual(result["pooled"]["estimate"], 4.5)
        self.assertAlmostEqual(result["pooled"]["se"], math.sqrt(0.125))
        self.assertIsNone(result["studies"][0]["input"].get("study_id"))
        self.assertIn("PDF pp. 1, 2", result["markdown"])
        studies = [{"study_id": s["study_id"], **s["input"]} for s in result["studies"]]
        self.assertEqual(analyze(Analysis(**BASE, studies=studies))["pooled"], result["pooled"])

    def test_no_double_counting_or_unmatched_groups(self):
        with self.assertRaisesRegex(ValueError, "one report"):
            analyze(
                Analysis(**(BASE | {"outcome": "Nightly cooling"})),
                (EXAMPLES / "extraction" / "checked.csv").read_text(),
            )
        for field, value, index in [
            ("group", "B", 1),
            ("study_id", "", 0),
            ("timepoint", "Winter", 0),
            ("unit", "kg", 2),
            ("unit", "sites", 0),
            ("unit", "", 1),
            ("decision", "pending", 1),
            ("operator", "<", 1),
            ("value", "NaN", 1),
            ("value", "0", 2),
            ("value", "3.5", 0),
            ("paper_id", "W1", 5),
            ("file", "1.pdf", 4),
            ("outcome", "", 0),
            ("page", "0", 1),
        ]:
            rows = extracted()
            rows[index][field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                analyze(Analysis(**BASE), export(rows))

    def test_invalid_csv(self):
        rows = extracted()
        for data in (
            "",
            export(rows[:3]),
            export(rows[:-1]),
            export(rows + rows[:1]),
            export(rows) + '"',
            export(rows) + ",extra",
            export(rows).replace("page,", "other,", 1),
        ):
            with self.assertRaises(ValueError):
                analyze(Analysis(**BASE), data)
        with self.assertRaises(ValueError):
            analyze(Analysis(**CONFIG), export(rows))
        with self.assertRaises(ValueError):
            analyze(Analysis(**BASE))

    def test_validation(self):
        for pair in (
            DIRECT[:1],
            [DIRECT[0], DIRECT[1] | {"study_id": "a"}],
            [DIRECT[0], DIRECT[1] | {"se": 0}],
            [DIRECT[0], DIRECT[1] | {"se": True}],
            [DIRECT[0], DIRECT[1] | {"estimate": math.inf}],
        ):
            with self.assertRaises(ValueError):
                estimates(pair)
        for changes in (
            {"studies": DIRECT},
            {"groups": ["X", "Y"]},
            {"model": "choose"},
            {"measure": "mean_difference", "groups": ["A", "a"]},
            {"measure": "mean_difference", "groups": []},
        ):
            with self.assertRaises(ValueError):
                Analysis(**(BASE | changes))

    def test_escaping_and_scale_invariance(self):
        title = "=SUM(1) <script> & | [link](x)"
        result = estimates([DIRECT[0] | {"study_id": title}, DIRECT[1]])
        ElementTree.fromstring(result["svg"])
        self.assertNotIn("<script>", result["svg"])
        self.assertNotIn("[link](x)", result["markdown"])
        self.assertIn("'=SUM", result["csv"])
        scaled = estimates(
            [s | {"estimate": s["estimate"] * 1e-10, "se": s["se"] * 1e-10} for s in DIRECT],
            "random",
        )
        self.assertAlmostEqual(scaled["pooled"]["estimate"] / 1e-10, 3.625)
        self.assertAlmostEqual(scaled["heterogeneity"]["tau2"] / 1e-20, 5.5)
        self.assertAlmostEqual(scaled["heterogeneity"]["i2_percent"], 68.75)

    def test_cli(self):
        def run(*args):
            return subprocess.run(
                [sys.executable, "-m", "papergraph.meta_cli", *args],
                capture_output=True,
                check=False,
                text=True,
                timeout=10,
            )

        self.assertEqual(run(DEMO).stdout, DEMO.with_name("report.md").read_text())
        ElementTree.fromstring(run(DEMO, "--format", "svg").stdout)
        with tempfile.TemporaryDirectory() as tmp:
            plan = Path(tmp) / "plan.json"
            plan.write_text(json.dumps(BASE))
            data = Path(tmp) / "accepted.csv"
            data.write_text(export(extracted()))
            report = run(plan, "--accepted", data, "--format", "json")
            self.assertEqual(json.loads(report.stdout)["k"], 2)
            self.assertEqual(run(plan).returncode, 1)
            self.assertEqual(run(DEMO, "--accepted", data).returncode, 1)


class MetaTool(unittest.IsolatedAsyncioTestCase):
    async def test_mcp(self):
        async with Client(server) as client:
            for params in (
                {"analysis": CONFIG},
                {"analysis": BASE, "accepted_csv": export(extracted())},
            ):
                reply = await client.call_tool("meta_analysis", params)
                self.assertFalse(reply.is_error, reply.content)
                self.assertIn("pooled", reply.structured_content)
                self.assertIn("<svg", reply.structured_content["svg"])
            for params in (
                {"analysis": BASE},
                {"analysis": CONFIG, "accepted_csv": "data"},
                {"analysis": BASE | {"model": "auto"}},
            ):
                self.assertTrue((await client.call_tool("meta_analysis", params)).is_error)

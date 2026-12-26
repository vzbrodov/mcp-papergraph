import csv
import io
import json
import math
import subprocess
import sys
import unittest
from pathlib import Path
from xml.etree import ElementTree

from mcp import Client

from papergraph.extraction import export
from papergraph.meta_analysis import Analysis, analyze
from papergraph.meta_diagnostics import diagnose, egger, student_p
from papergraph.server import server

DEMO = Path(__file__).resolve().parents[1] / "examples" / "meta"
SIX = json.loads((DEMO / "analysis.json").read_text())
TWELVE = json.loads((DEMO / "twelve.json").read_text())


def direct(values, **changes):
    studies = [{"study_id": f"S{i}", "estimate": value, "se": 1} for i, value in enumerate(values)]
    return Analysis(**(TWELVE | {"studies": studies, "model": "fixed"} | changes))


class Diagnostics(unittest.TestCase):
    def test_omissions_match_independent_refits(self):
        for model in ["fixed", "random"]:
            config = SIX | {"model": model}
            result = diagnose(Analysis(**config))
            baseline = analyze(Analysis(**config))
            for key in ("pooled", "studies", "heterogeneity"):
                self.assertEqual(result[key], baseline[key])
            self.assertEqual(len(result["leave_one_out"]), 6)
            for i, row in enumerate(result["leave_one_out"]):
                studies = config["studies"].copy()
                omitted = studies.pop(i)
                refit = analyze(Analysis(**(config | {"studies": studies})))
                self.assertEqual(row["omitted"], omitted["study_id"])
                self.assertEqual(row["k"], 5)
                for key in ("estimate", "se", "lower", "upper"):
                    self.assertEqual(row[key], refit["pooled"][key])
                for key in ("i2_percent", "tau2"):
                    self.assertEqual(row[key], refit["heterogeneity"][key])
                self.assertEqual(row["change"], row["estimate"] - result["pooled"]["estimate"])
        self.assertEqual(result["sensitivity"]["most_influential"], ["Fir Lake"])
        self.assertEqual(result["sensitivity"]["sign_reversals"], 0)
        self.assertEqual(result["sensitivity"]["intervals_including_zero"], 0)
        self.assertEqual(result["egger"]["status"], "skipped")
        self.assertNotIn("p_value", result["egger"])
        self.assertIn("publication bias", result["markdown"])

    def test_two_studies(self):
        result = diagnose(direct([1, 2]))
        self.assertEqual(result["leave_one_out"], [])
        self.assertEqual(result["sensitivity"]["status"], "skipped")
        self.assertIn("At least three", result["markdown"])
        self.assertEqual(list(csv.DictReader(io.StringIO(result["csv"]))), [])
        self.assertEqual(len(ElementTree.fromstring(result["svg"]).findall(".//{*}circle")), 2)

    def test_sign_and_ties(self):
        result = diagnose(direct([-3, -3, 12]))
        self.assertEqual(result["sensitivity"]["sign_reversals"], 1)
        self.assertEqual(result["sensitivity"]["most_influential"], ["S2"])
        self.assertTrue(result["leave_one_out"][2]["sign_reversed"])
        self.assertFalse(result["leave_one_out"][2]["includes_zero"])
        ties = diagnose(direct([-1, 0, 1]))
        self.assertEqual(ties["sensitivity"]["most_influential"], ["S0", "S2"])
        self.assertEqual(ties["sensitivity"]["intervals_including_zero"], 3)
        equal = diagnose(direct([2, 2, 2]))
        self.assertEqual(equal["sensitivity"]["most_influential"], [])
        self.assertIn("No omission changed", equal["markdown"])

    def test_classical_egger(self):
        # Direct 50-digit normal equations. For df=10 the p-value follows by
        # integrating (1-u²)^4 from |t|/sqrt(10+t²) to 1 and normalizing.
        test = diagnose(Analysis(**TWELVE))["egger"]
        self.assertEqual(test["status"], "computed")
        self.assertEqual(test["df"], 10)
        self.assertAlmostEqual(test["intercept"], -2.073424527722037, places=12)
        self.assertAlmostEqual(test["se"], 0.706858936346028, places=12)
        self.assertAlmostEqual(test["t"], -2.933293223171526, places=12)
        self.assertAlmostEqual(test["p_value"], 0.01495621496667019, places=13)
        scaled = [
            row | {"estimate": row["estimate"] * 100 + 3, "se": row["se"] * 100}
            for row in TWELVE["studies"]
        ]
        for key in ("intercept", "se", "t", "p_value"):
            self.assertAlmostEqual(egger(scaled)[key], test[key], places=12)

    def test_egger_skips_unsupported_data(self):
        rows = TWELVE["studies"]
        self.assertEqual(egger(rows[:10])["status"], "computed")
        for studies, reason in [
            (rows[:9], "Fewer"),
            ([r | {"se": 1} for r in rows], "similar"),
            ([r | {"se": 1 + r["se"] / 10} for r in rows], "similar"),
            ([r | {"estimate": 2} for r in rows], "residual"),
            ([r | {"estimate": 2 + 3 * r["se"]} for r in rows], "residual"),
        ]:
            test = egger(studies)
            self.assertEqual(test["status"], "skipped")
            self.assertIn(reason, test["reason"])
            self.assertNotIn("p_value", test)

    def test_two_sided_t(self):
        for df, t in [(8, 2.306004135204166), (9, 2.2621571628540993), (98, 1.984467454426692)]:
            self.assertAlmostEqual(student_p(t, df), 0.05, places=9)
            self.assertEqual(student_p(t, df), student_p(-t, df))
        self.assertEqual(student_p(0, 98), 1)
        self.assertAlmostEqual(student_p(1, 98), 0.3197732875086, places=12)
        self.assertAlmostEqual(student_p(0.1, 98), 0.92054861154145, places=12)
        self.assertTrue(0 < student_p(1000, 98) < 1e-180)

    def test_plot_orientation_and_center(self):
        result = diagnose(Analysis(**TWELVE))
        fixed = analyze(Analysis(**(TWELVE | {"model": "fixed"})))
        self.assertEqual(result["funnel"]["center"], fixed["pooled"]["estimate"])
        self.assertNotEqual(result["funnel"]["center"], result["pooled"]["estimate"])
        root = ElementTree.fromstring(result["svg"])
        points = root.findall(".//{*}circle")
        self.assertEqual(len(points), 12)
        y = [float(p.get("cy")) for p in points]
        self.assertEqual(y, sorted(y))
        self.assertLess(float(points[1].get("cx")), float(points[0].get("cx")))
        self.assertEqual(len(root.findall(".//{*}polygon")), 1)
        self.assertIn("0.01496", result["svg"])
        self.assertIn("Egger test skipped", diagnose(Analysis(**SIX))["svg"])

    def test_csv_import_and_source_trace(self):
        data = []
        for i in range(1, 4):
            for key, value in [("n", "25"), ("mean", str(i)), ("sd", "2")]:
                data.append(
                    {
                        "row": len(data) + 1,
                        "paper_id": f"W{i}",
                        "file": f"{i}.pdf",
                        "page": 2,
                        "study_id": f"Site {i}",
                        "decision": "accept",
                        "outcome": "Temperature",
                        "field": "sample_size" if key == "n" else "statistic",
                        "measure": key,
                        "value": value,
                        "operator": "=",
                        "unit": "nights" if key == "n" else "K",
                    }
                )
        plan = Analysis(outcome="Temperature", unit="K", model="fixed", measure="mean")
        result = diagnose(plan, export(data))
        self.assertEqual(result["studies"][0]["source"]["paper_id"], "W1")
        self.assertEqual(result["pooled"]["estimate"], 2)
        self.assertEqual(result["leave_one_out"][0]["estimate"], 2.5)
        with self.assertRaises(ValueError):
            diagnose(plan, export(data[:-1]))

    def test_escaping_and_maximum_batch(self):
        title = "=SUM(A1) | <script> & [link](x)"
        plan = direct([float(i % 5) for i in range(100)], outcome=title)
        plan.studies[0].study_id = title
        out = diagnose(plan)
        self.assertNotIn("<script>", out["svg"])
        self.assertNotIn("[link](x)", out["markdown"])
        self.assertEqual(len(ElementTree.fromstring(out["svg"]).findall(".//{*}circle")), 100)
        self.assertEqual(len(out["leave_one_out"]), 100)
        self.assertIn("'=SUM", out["csv"])
        self.assertTrue(math.isfinite(out["sensitivity"]["max_abs_change"]))

    def test_cli(self):
        def run(fmt):
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "papergraph.meta_cli",
                    DEMO / "twelve.json",
                    "--diagnostics",
                    "--format",
                    fmt,
                ],
                check=True,
                capture_output=True,
                text=True,
                timeout=10,
            )
            return result.stdout

        data = json.loads(run("json"))
        self.assertEqual(run("csv"), data["csv"])
        self.assertEqual(run("markdown"), data["markdown"] + "\n")
        self.assertEqual(run("svg"), data["svg"] + "\n")
        self.assertEqual(len(list(csv.DictReader(io.StringIO(data["csv"])))), 12)


class Tool(unittest.IsolatedAsyncioTestCase):
    async def test_mcp(self):
        async with Client(server) as client:
            reply = await client.call_tool("meta_diagnostics", {"analysis": TWELVE})
            self.assertFalse(reply.is_error, reply.content)
            self.assertEqual(reply.structured_content, diagnose(Analysis(**TWELVE)))
            invalid = await client.call_tool(
                "meta_diagnostics", {"analysis": SIX, "accepted_csv": "mixed"}
            )
            self.assertTrue(invalid.is_error)

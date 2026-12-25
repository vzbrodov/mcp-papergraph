import hashlib
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import setup_mcp
from papergraph import semantic
from papergraph.evidence import passages, rank, review
from papergraph.pdf import parse_pages


class Setup(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.model = self.root / "target"
        self.enterContext(patch.object(semantic, "MODEL", self.model))
        self.enterContext(
            patch.dict(
                semantic.ASSETS,
                {"onnx/model.onnx": hashlib.sha256(b"sample").hexdigest()},
                clear=True,
            )
        )

    def test_local_model(self):
        (self.root / "model.onnx").write_bytes(b"sample")
        with patch.object(semantic, "urlopen") as download:
            semantic.prepare(self.root)
            self.assertTrue(semantic.installed())
            semantic.prepare(None)
            download.assert_not_called()

    def test_bad_download(self):
        with (
            patch.object(semantic, "urlopen", return_value=BytesIO(b"wrong file")),
            self.assertRaisesRegex(ValueError, "File check failed"),
        ):
            semantic.prepare(None)
        self.assertFalse(semantic.installed())
        self.assertEqual(list(self.model.iterdir()), [])

    def test_setup_commands(self):
        entry = setup_mcp.settings(self.root, semantic=True)
        self.assertNotEqual(entry["command"], str(setup_mcp.SERVER))
        for client in ["codex", "claude"]:
            args = setup_mcp.add_command(client, entry)
            self.assertEqual(args[-1], str(setup_mcp.SEMANTIC_SERVER))
            self.assertIn(f"PAPERGRAPH_PDF_DIR={self.root.resolve()}", args)


class Ranking(unittest.TestCase):
    def setUp(self):
        self.pages = parse_pages("1. Results\nThe rotation period is 1.2 h.\fThe mass is 7 kg.")
        self.chunks = list(passages(self.pages))

    def test_paraphrase_and_no_match(self):
        query = "spin rate"
        self.assertEqual(rank(self.chunks, query, 2), [])
        hits = rank(self.chunks, query, 2, mode="semantic", scores=[0.6, 0.05])
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["matched_terms"], [])
        self.assertEqual(hits[0]["page"], 1)
        self.assertEqual(hits[0]["similarity"], 0.6)

    def test_exact_number(self):
        hits = rank(self.chunks, "mass 1.2", 2, mode="hybrid", scores=[0.1, 0.9])
        self.assertEqual(hits[0]["page"], 1)
        self.assertEqual(hits[0]["matched_terms"], ["1.2"])

    def test_no_model(self):
        with (
            patch("papergraph.evidence.load_pdf", return_value=self.pages),
            patch.object(semantic, "installed", return_value=False),
            patch.object(semantic, "similarities") as model,
        ):
            result = review(["test.pdf"], {"A": "mass"}, 1)
            self.assertEqual(result["papers"][0]["mode"], "keyword")
            with self.assertRaisesRegex(ValueError, "semantic"):
                review(["test.pdf"], {"A": "mass"}, 1, mode="semantic")
            model.assert_not_called()

    def test_auto_fallback(self):
        with (
            patch("papergraph.evidence.load_pdf", return_value=self.pages),
            patch.object(semantic, "installed", return_value=True),
            patch.object(semantic, "MAX_PASSAGES", 1),
        ):
            fallback = review(["test.pdf"], {"A": "mass"}, 1)["papers"][0]
            self.assertEqual(fallback["mode"], "keyword")
            self.assertIn("warning", fallback)
            self.assertEqual(fallback["matches"]["A"][0]["page"], 2)
            explicit = review(["test.pdf"], {"A": "mass"}, 1, mode="hybrid")
            self.assertIn("error", explicit["papers"][0])

    def test_reference_list(self):
        pages = parse_pages("Methods\nA sample.\nReferences\nA source.")
        chunks = list(passages(pages))
        hits = rank(chunks, "orbit", 2, mode="semantic", scores=[0.1, 0.9])
        self.assertEqual(hits, [])

    @unittest.skipUnless(semantic.installed(), "Run setup with --semantic for the model test")
    def test_real_model(self):
        pages = parse_pages("The observed mass is ten kilograms.\fA field of red roses.")
        with patch("papergraph.evidence.load_pdf", return_value=pages):
            result = review(["example.pdf"], {"weight": "How much does this object weigh?"}, 1)
            item = result["papers"][0]
            self.assertEqual(item["mode"], "hybrid")
            match = item["matches"]["weight"][0]
            self.assertEqual(match["page"], 1)
            self.assertEqual(match["matched_terms"], [])
            with patch.object(semantic.Encoder, "batch", side_effect=AssertionError("Cache miss")):
                repeated = review(
                    ["example.pdf"], {"weight": "How much does this object weigh?"}, 1
                )
                self.assertEqual(result, repeated)

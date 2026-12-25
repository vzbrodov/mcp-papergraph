import json
import os
import shutil
import subprocess
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

import setup_mcp as setup


class ClientSetup(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.pdf_dir = self.home / "Research papers"
        self.pdf_dir.mkdir()
        self.entry = setup.settings(self.pdf_dir)

    def test_preview(self):
        with patch.dict(os.environ, ADS_API_TOKEN="sample"):
            toml = setup.config_text("codex", self.entry)
            desktop = setup.config_text("desktop", self.entry)
        self.assertEqual(tomllib.loads(toml)["mcp_servers"]["papergraph"], self.entry)
        self.assertEqual(json.loads(desktop)["mcpServers"]["papergraph"], self.entry)
        self.assertNotIn("sample", toml + desktop)
        self.assertNotIn("env", setup.settings(None))
        with self.assertRaises(ValueError):
            setup.settings(self.home / "missing")

    def test_project_setup(self):
        entry = setup.settings(self.pdf_dir, tex_dir=self.home)
        self.assertEqual(entry["env"]["PAPERGRAPH_TEX_DIR"], str(self.home.resolve()))
        self.assertEqual(entry["env"]["PAPERGRAPH_PDF_DIR"], str(self.pdf_dir.resolve()))
        for client in ("codex", "claude", "desktop"):
            self.assertIn("PAPERGRAPH_TEX_DIR", setup.config_text(client, entry))
        with self.assertRaisesRegex(ValueError, "tex-dir"):
            setup.settings(None, tex_dir=self.home / "missing")

    def test_zotero_setup(self):
        entry = setup.settings(None, zotero=True)
        self.assertEqual(entry["env"], {"PAPERGRAPH_ZOTERO": "1"})
        both = setup.settings(self.pdf_dir, semantic=True, zotero_storage=self.home)
        self.assertEqual(both["env"]["PAPERGRAPH_ZOTERO_STORAGE"], str(self.home.resolve()))
        self.assertEqual(both["env"]["PAPERGRAPH_ZOTERO"], "1")
        self.assertIn("PAPERGRAPH_PDF_DIR", both["env"])
        for client in ("codex", "claude", "desktop"):
            self.assertIn("PAPERGRAPH_ZOTERO", setup.config_text(client, both))
        with self.assertRaises(ValueError):
            setup.settings(None, zotero_storage=self.home / "absent")

    def test_claude_command(self):
        args = setup.add_command("claude", self.entry)
        self.assertEqual(
            args,
            [
                "claude",
                "mcp",
                "add",
                "--env",
                f"PAPERGRAPH_PDF_DIR={self.pdf_dir.resolve()}",
                "--transport",
                "stdio",
                "--scope",
                "user",
                "papergraph",
                "--",
                str(setup.SERVER),
            ],
        )

    def test_desktop_merge(self):
        path = self.home / "config.json"
        old = {"theme": "dark", "mcpServers": {"other": {"command": "other"}}}
        path.write_text(json.dumps(old))
        setup.update_desktop(path, self.entry)
        setup.update_desktop(path, self.entry)
        new = json.loads(path.read_bytes())
        self.assertEqual(new["mcpServers"].pop("papergraph"), self.entry)
        self.assertEqual(new, old)

    def test_desktop_conflict(self):
        path = self.home / "config.json"
        for raw in [
            b"broken",
            b'{"mcpServers":[]}',
            b'{"mcpServers":{"papergraph":{"command":"custom"}}}',
        ]:
            path.write_bytes(raw)
            with self.assertRaises((ValueError, TypeError)):
                setup.update_desktop(path, self.entry)
            self.assertEqual(path.read_bytes(), raw)

    def test_existing_cli_entry(self):
        with patch(
            "setup_mcp.subprocess.run",
            return_value=subprocess.CompletedProcess(
                [], 0, stdout=b'{"transport":{"command":"other"}}'
            ),
        ) as run:
            for client in ("codex", "claude"):
                with self.assertRaisesRegex(ValueError, "already exists"):
                    setup.register_cli(client, self.entry)
            self.assertEqual(run.call_count, 2)

    @unittest.skipUnless(shutil.which("codex"), "Install Codex CLI to test registration")
    def test_codex_with_temp_profile(self):
        with patch.dict(os.environ, CODEX_HOME=str(self.home)):
            setup.register_cli("codex", self.entry)
            setup.register_cli("codex", self.entry)
            result = subprocess.run(
                ["codex", "mcp", "get", "papergraph", "--json"],
                check=True,
                capture_output=True,
                timeout=20,
            )
            transport = json.loads(result.stdout)["transport"]
            self.assertEqual(transport["command"], self.entry["command"])
            self.assertEqual(transport["env"], self.entry["env"])
            with self.assertRaises(ValueError):
                setup.register_cli("codex", setup.settings(None))

# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Install PaperGraph from this folder and connect a local MCP client."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BIN = "Scripts" if os.name == "nt" else "bin"
PYTHON = "python.exe" if os.name == "nt" else "python"
COMMAND = "mcp-papergraph.exe" if os.name == "nt" else "mcp-papergraph"
SERVER = ROOT / ".venv" / BIN / COMMAND
SEMANTIC_SERVER = ROOT / ".venv-semantic" / BIN / COMMAND


def settings(
    pdf_dir: Path | None,
    semantic: bool = False,
    zotero: bool = False,
    zotero_storage: Path | None = None,
    tex_dir: Path | None = None,
) -> dict:
    entry = {"command": str(SEMANTIC_SERVER if semantic else SERVER)}
    if pdf_dir is not None:
        folder = pdf_dir.expanduser().resolve()
        if not folder.is_dir():
            raise ValueError("Choose an existing folder for --pdf-dir.")
        entry["env"] = {"PAPERGRAPH_PDF_DIR": str(folder)}
    if tex_dir is not None:
        folder = tex_dir.expanduser().resolve()
        if not folder.is_dir():
            raise ValueError("Choose an existing project folder for --tex-dir.")
        entry.setdefault("env", {})["PAPERGRAPH_TEX_DIR"] = str(folder)
    if zotero or zotero_storage:
        entry.setdefault("env", {})["PAPERGRAPH_ZOTERO"] = "1"
        if zotero_storage:
            storage = zotero_storage.expanduser().resolve()
            if not storage.is_dir():
                raise ValueError("Choose the existing Zotero storage folder.")
            entry["env"]["PAPERGRAPH_ZOTERO_STORAGE"] = str(storage)
    return entry


def config_text(client: str, entry: dict) -> str:
    if client != "codex":
        return json.dumps({"mcpServers": {"papergraph": entry}}, indent=2, ensure_ascii=False)
    lines = [
        "[mcp_servers.papergraph]",
        "command = " + json.dumps(entry["command"], ensure_ascii=False),
    ]
    if "env" in entry:
        lines += ["", "[mcp_servers.papergraph.env]"]
        lines += [f"{k} = {json.dumps(v, ensure_ascii=False)}" for k, v in entry["env"].items()]
    return "\n".join(lines)


def add_command(client: str, entry: dict) -> list[str]:
    env = [arg for k, v in entry.get("env", {}).items() for arg in ("--env", f"{k}={v}")]
    if client == "codex":
        return ["codex", "mcp", "add", "papergraph", *env, "--", entry["command"]]
    return [
        "claude",
        "mcp",
        "add",
        *env,
        "--transport",
        "stdio",
        "--scope",
        "user",
        "papergraph",
        "--",
        entry["command"],
    ]


def desktop_path() -> Path:
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    elif os.name == "nt":
        base = Path(os.environ["APPDATA"])
    else:
        base = Path.home() / ".config"
    return base / "Claude" / "claude_desktop_config.json"


def update_desktop(path: Path, entry: dict) -> None:
    if not path.parent.is_dir() or path.is_symlink():
        raise ValueError("Open Claude Desktop settings first, or use --print-config.")
    original = path.read_bytes() if path.exists() else None
    try:
        data = json.loads(original) if original is not None else {}
    except (ValueError, UnicodeError):
        raise ValueError("Check the JSON in Claude Desktop settings. No changes made.") from None
    if not isinstance(data, dict) or not isinstance(data.setdefault("mcpServers", {}), dict):
        raise TypeError("Expected an mcpServers object. No changes made.")
    servers = data["mcpServers"]
    if "papergraph" in servers:
        if servers["papergraph"] == entry:
            return
        raise ValueError("Claude Desktop already has a different papergraph entry. Check it first.")
    servers["papergraph"] = entry
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        temp = Path(f.name)
        f.write((json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode())
    try:
        if (path.read_bytes() if path.exists() else None) != original:
            raise ValueError("Settings changed during setup. Please try again.")
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def register_cli(client: str, entry: dict) -> None:
    # Reading a server can return secret values. Never echo that output.
    current = subprocess.run(
        [client, "mcp", "get", "papergraph", *(["--json"] if client == "codex" else [])],
        capture_output=True,
        check=False,
        timeout=30,
    )
    if current.returncode == 0:
        if client == "codex":
            config = json.loads(current.stdout)
            found = config.get("transport") or {}
            if (
                config.get("enabled")
                and found.get("type") == "stdio"
                and found.get("command") == entry["command"]
                and not found.get("args")
                and all(
                    (found.get("env") or {}).get(k) == entry.get("env", {}).get(k)
                    for k in (
                        "PAPERGRAPH_PDF_DIR",
                        "PAPERGRAPH_TEX_DIR",
                        "PAPERGRAPH_ZOTERO",
                        "PAPERGRAPH_ZOTERO_STORAGE",
                    )
                )
            ):
                return
        raise ValueError(f"An entry already exists. Check it with {client} mcp get papergraph.")
    if client == "codex" and b"no mcp server named" not in current.stderr.lower():
        raise ValueError("Could not check Codex settings. Run codex mcp list.")
    subprocess.run(add_command(client, entry), check=True, timeout=30)


def install(entry: dict, model_dir: Path | None = None) -> None:
    server = Path(entry["command"])
    semantic = server == SEMANTIC_SERVER
    python = server.with_name(PYTHON)
    if not python.is_file():
        version = "3.13" if semantic else sys.executable
        subprocess.run(["uv", "venv", "--python", version, str(server.parent.parent)], check=True)
    package = str(ROOT) + ("[semantic]" if semantic else "")
    subprocess.run(
        [
            "uv",
            "pip",
            "install",
            "--python",
            str(python),
            "--reinstall-package",
            "mcp-papergraph",
            package,
        ],
        check=True,
    )
    if semantic:
        prepare = [str(python), "-m", "papergraph.semantic"]
        if model_dir:
            prepare.extend(["--model-dir", str(model_dir.expanduser().resolve())])
        subprocess.run(prepare, check=True)
    env = os.environ.copy()
    env.pop("PAPERGRAPH_PDF_DIR", None)
    env.pop("PAPERGRAPH_TEX_DIR", None)
    env.update(entry.get("env", {}))
    subprocess.run([str(server), "--self-test"], env=env, check=True, timeout=40)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("client", choices=["codex", "claude", "desktop"])
    parser.add_argument(
        "--tex-dir", type=Path, help="Share a LaTeX project folder with the client."
    )
    parser.add_argument("--pdf-dir", type=Path, help="Share PDFs in this folder with the client.")
    parser.add_argument(
        "--print-config", action="store_true", help="Print settings only. No changes."
    )
    parser.add_argument(
        "--semantic", action="store_true", help="Install local English search with MiniLM."
    )
    parser.add_argument(
        "--model-dir",
        type=Path,
        help="Use local MiniLM files instead of downloading them. Enables --semantic.",
    )
    parser.add_argument(
        "--zotero", action="store_true", help="Read My Library in the local Zotero app."
    )
    parser.add_argument(
        "--zotero-storage", type=Path, help="Use a custom Zotero storage folder. Enables --zotero."
    )
    args = parser.parse_args()
    try:
        entry = settings(
            args.pdf_dir,
            args.semantic or args.model_dir is not None,
            args.zotero,
            args.zotero_storage,
            args.tex_dir,
        )
        if args.print_config:
            print(config_text(args.client, entry))
            return
        if not shutil.which("uv"):
            raise ValueError("Install uv first. See the README for the setup link.")
        if args.client != "desktop" and not shutil.which(args.client):
            raise ValueError(f"Install the {args.client} CLI first, or use --print-config.")
        install(entry, args.model_dir)
        if args.client == "desktop":
            update_desktop(desktop_path(), entry)
        else:
            register_cli(args.client, entry)
    except (OSError, TypeError, ValueError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"Setup failed. {exc}\n")
    print("PaperGraph is ready. Restart your app and ask it to list the PaperGraph tools.")


if __name__ == "__main__":
    main()

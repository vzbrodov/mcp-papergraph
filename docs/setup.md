[PaperGraph](../README.md) · **Setup** · [Search](search.md) · [LaTeX](latex.md) · [Reviews](reviews.md) · [Manuscripts](manuscripts.md) · [Tools](tools.md)

# Local setup and optional features

- [Quick start](#quick-start)
- [Use your Zotero library](#use-your-zotero-library)
- [Include local PDFs](#include-local-pdfs)
- [Search PDFs by meaning](#search-pdfs-by-meaning)
- [Check or change your setup](#check-or-change-your-setup)
- [Run the tests](#run-the-tests)

## Quick start

For Codex or Claude Code, you can [connect directly from GitHub](../README.md#connect-from-github-without-a-local-project-folder).
Use a local copy for the command-line examples, Claude Desktop or the setup options below.

Download or clone [PaperGraph](https://github.com/vzbrodov/mcp-papergraph), install
[uv](https://docs.astral.sh/uv/getting-started/installation/) and open a terminal in the project folder.
Pick **one** command.

| App | Run this command |
| --- | --- |
| [Codex](https://developers.openai.com/codex/mcp/) | `uv run setup_mcp.py codex` |
| [Claude Code](https://code.claude.com/docs/en/mcp) | `uv run setup_mcp.py claude` |
| [Claude Desktop](https://modelcontextprotocol.io/docs/develop/connect-local-servers) | `uv run setup_mcp.py desktop` |

For Codex or Claude Code, make sure the app command works in your terminal.
For Claude Desktop, open the app once and quit it before setup.

Setup installs PaperGraph in `.venv`, tests the local connection and adds the
server to your app. Keep the project folder in place. The app uses the local
copy and can start it offline. Restart the app and open a new chat.

**First test** — ask your app to use PaperGraph to check `\cite{Test}` against
an empty bibliography. It should report the missing key `Test`. This test needs
no API keys or online libraries.

**Try an open PDF** — install [Poppler](https://poppler.freedesktop.org/) and
ask your app to [find a passage and cite it](search.md#open-a-paper-and-cite-a-page).
You can use this with the basic setup. You do not need a PDF folder.

## Use your Zotero library

You can read **My Library** in the Zotero desktop app. This option is off
by default. You do not need a Zotero account or an API key.

1. In Zotero, open **Settings → Advanced**. Turn on
   [Allow other applications on this computer to communicate with Zotero](https://www.zotero.org/support/dev/web_api/v3/local_api).
   Keep Zotero open.
2. If you already use PaperGraph, [remove the old entry](#check-or-change-your-setup).
   Pick one command below. Keep any other options you use, such as `--semantic`.
3. Restart your AI app and open a new chat.

```sh
uv run setup_mcp.py codex --zotero
uv run setup_mcp.py claude --zotero
uv run setup_mcp.py desktop --zotero
```

> Find papers by Priem in my Zotero library. Show the titles and years.
> Give me BibTeX and a LaTeX citation for the 2022 paper. Keep my citation key.

> Open the saved PDF for that paper. Find the page that describes the data.
> Show the passage and the page number. Use only my local files.

To test the connection, run `uv run --no-sync mcp-papergraph --check-zotero`
in the project folder. For the search version, use the
[server in `.venv-semantic`](#check-or-change-your-setup) with `--check-zotero`.
The test prints the connection status and keeps your collection names private.

**What your app can read** — the Zotero tools use the local API on
`127.0.0.1:23119`. They only read data. They can search all of My Library.
A collection filter limits one search. Your AI app receives the results and
may save them in the chat. Only turn this on if you trust the app.

- Use `list_zotero_collections` to find a `collection_key`. Pass it to
  `search_zotero` with a title, author, year or tag. To see more results,
  use `next_offset` as the next `offset`. Pass the `citation_id` values to
  [`build_bibliography`](latex.md#cite-several-papers-at-once) to cite several results.
- Pass `item_key` to `open_zotero_item`. It returns the abstract, PDF list,
  BibTeX and a LaTeX command when available. It checks the Zotero citation
  key first, then `Citation Key:` in `Extra`. If both are empty, it uses
  `Zotero` plus the item key. It does not save this key in Zotero.
  Check the entry before use. Some item types use `@misc`.
- Set `include_notes` to `true` to read notes attached to the paper. Each
  preview has up to 1,500 characters. The tool skips notes by default.
- Set `with_pdf` to `true` to open one stored PDF. If there are several,
  choose an `attachment_key` from the list. Pass `file` to `read_pdf` or
  `find_evidence`. For a [local draft check](latex.md#check-the-claims-in-a-draft),
  pass `pdfs` to `audit_citations` and set `fetch_open` to `false`.

For PDFs, install [Poppler](https://poppler.freedesktop.org/) and open the
attachment in Zotero once to make sure it is on your computer. PaperGraph
reads stored copies in `~/Zotero/storage`. It skips linked files and group
libraries. If you moved your [Zotero data folder](https://www.zotero.org/support/zotero_data),
add `--zotero-storage "/path/to/Zotero/storage"` to setup. You do not need
`--pdf-dir` for Zotero.

## Include local PDFs

Add `--pdf-dir` to the setup command **when you first connect**. For example, on
macOS or Linux, if your papers are in a folder called `Papers` in your home folder, run

```sh
uv run setup_mcp.py codex --pdf-dir "$HOME/Papers"
```

Only pick a folder you want to share with your app. See [PDF tools](search.md#read-and-compare-local-pdfs)
for Poppler and examples. You can leave out this option for online search and BibTeX.

## Search PDFs by meaning

This option is for English papers. It can find a passage about “rotation period”
when you ask “How fast does the asteroid spin?” Use the same setup command
with `--semantic`. Pick one app.

```sh
uv run setup_mcp.py codex --semantic --pdf-dir "$HOME/Papers"
uv run setup_mcp.py claude --semantic --pdf-dir "$HOME/Papers"
uv run setup_mcp.py desktop --semantic --pdf-dir "$HOME/Papers"
```

If you already use the basic setup, [remove the old entry](#check-or-change-your-setup)
before you switch. Setup keeps the two versions in separate folders.
The search version uses Python 3.13 in `.venv-semantic`. It downloads the
[MiniLM model](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2)
(about 91 MB) and checks both files. The basic setup does not install the model.

If you already have the [model files](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/tree/1110a243fdf4706b3f48f1d95db1a4f5529b4d41),
put `tokenizer.json` and `onnx/model.onnx` in one folder as `tokenizer.json` and
`model.onnx`. Use `--model-dir /path/to/folder` instead of `--semantic`.
The app still needs the Python packages for the first setup.

The model runs on your CPU. PaperGraph keeps recent search vectors in memory
until you stop the server. No PDF text goes to a model service. Your AI app
receives the passages it asks for.

## Check or change your setup

- Codex and Claude Code use your user settings. The server is available across projects.
  Use `codex mcp get papergraph` or `claude mcp get papergraph` to see the entry.
- To switch versions or change the folder, remove the old entry first. Run `codex mcp remove papergraph`
  or `claude mcp remove --scope user papergraph`, then run setup again.
- Claude Desktop keeps the other entries in `claude_desktop_config.json`.
  In **Settings → Developer → Edit Config**, you can change or remove the
  `papergraph` entry under `mcpServers`. Restart the app after a change.
- To see the settings without changing them, add `--print-config` to the setup
  command. It prints TOML for Codex and JSON for Claude. If you install by hand,
  run `uv venv` and `uv pip install .` before you use the settings.
- In the project folder, run `uv run --no-sync mcp-papergraph --self-test` for
  a local MCP test. Run `uv run --no-sync mcp-papergraph --check` to test the
  online libraries. The second test skips NASA ADS if you have no token.
  For the search version, run `.venv-semantic/bin/mcp-papergraph --self-test`
  or `.venv-semantic\Scripts\mcp-papergraph.exe --self-test` on Windows.

## Run the tests

After you install the project, run these commands from the project folder.

```sh
uv pip install --group dev
uv run --no-sync python -m unittest discover -s tests -v
uv run --no-sync ruff check setup_mcp.py src tests
```

If Codex CLI is on your computer, one test uses a temporary Codex profile.
The tests use sample API replies. They also start a local MCP client and server.
If you have `pdflatex` and `bibtex`, one test builds a PDF. With Poppler and
`pdflatex`, another test creates two papers and compares them through MCP.
If you have Graphviz, one test also builds a citation map and checks its arrows.
After you change the source, run `uv pip install --reinstall-package mcp-papergraph .` again.

# PaperGraph

Find a paper, see who cites it, and get a reference for LaTeX.

PaperGraph is a small [MCP](https://modelcontextprotocol.io/) server. It runs on your
computer. Your AI app can use it to search arXiv, OpenAlex and Crossref.

## Try it

> Find five papers about asteroid light curves. Include BibTeX for each paper.
> Show me which version I would cite.

> Pick two papers from the list. Which sources do they both cite?

> Give me a LaTeX citation for arXiv:2205.01833v2. Use the key Priem2022.

The last example gives you `\cite{Priem2022}` and a [BibTeX entry](examples/references.bib).
You can try the [LaTeX file](examples/main.tex) and the BibTeX file in a new Overleaf project.
Upload both files and click **Recompile**. This example uses the
[OpenAlex paper by Priem, Piwowar and Orr](https://arxiv.org/abs/2205.01833v2).

## Set up the server

You need Python 3.12 or later and [uv](https://docs.astral.sh/uv/).
Open a terminal in the project folder.

```sh
uv venv
uv pip install .
```

Add the server to an MCP app that supports **stdio**. Here is a common JSON format.
Change the path to match your computer.

```json
{
  "mcpServers": {
    "papergraph": {
      "command": "/full/path/to/mcp-papergraph/.venv/bin/mcp-papergraph"
    }
  }
}
```

On Windows, use the path to `.venv\Scripts\mcp-papergraph.exe`.
Restart the app. Ask it to list the PaperGraph tools. The app starts the server for you.

## Six tools

| Tool | What you can do |
| --- | --- |
| `search_papers` | Search by topic or title. Set `with_bibtex` to `true` for ready-to-use entries. |
| `get_paper` | Read the title, authors, year, abstract and links when available. |
| `follow_citations` | Use `references` for papers the authors cite. Use `citations` for papers that cite them. |
| `shared_references` | Find sources that two papers both cite. |
| `cite_paper` | Get one BibTeX entry and a LaTeX command. You can choose the key. |
| `check_bibliography` | Paste LaTeX and BibTeX text. Find missing, unused and repeated keys. |

Use a DOI, an arXiv ID, an OpenAlex work ID or a link to that record.
For example, use `10.7717/peerj.4375`, `2205.01833v2` or `W2741809807`.

### Search and cite

Here are sample arguments for `search_papers`.

```json
{
  "query": "asteroid light curves",
  "sources": ["crossref", "arxiv", "openalex"],
  "limit": 5,
  "with_bibtex": true
}
```

The server takes one result from each list in turn. It joins records with a shared
ID and keeps the links. The first matching record supplies the citation. Check
`citation.source` and `citation.url` to see the exact record. Look at `errors` if
one library did not answer. You can ask for 1 to 20 results.

An arXiv ID cites the preprint. Include the version, such as `v2`, if it matters.
If the authors give a journal DOI, use that DOI with `cite_paper` to get the journal
record from Crossref. The two versions can have different titles or dates.
OpenAlex can group several versions in one record.

### Add a citation to LaTeX

1. Copy the `bibtex` field into `references.bib`.
2. Put the `latex` field where you cite the paper, for example `\cite{Priem2022}`.
3. For a new BibTeX project, add these lines before `\end{document}`.

```tex
\bibliographystyle{plain}
\bibliography{references}
```

If your journal has a template, keep its style. For a project that uses
`biblatex`, use `\addbibresource{references.bib}` in the preamble and
`\printbibliography` near the end. Use Biber with that setup.

Check the names, title and year before you submit. Review math and special
characters by hand. PaperGraph escapes LaTeX commands in titles as plain text.
The key check works with common commands like `\cite`, `\citep` and `\textcite`.
It only sees the text you send. It cannot read other files or run custom commands.

## Data and limits

- [arXiv](https://info.arxiv.org/help/api/user-manual.html) has preprints.
  Run one server at a time. It waits at least three seconds between arXiv requests.
  The [limit](https://info.arxiv.org/help/api/tou.html) applies across your machines.
- [OpenAlex](https://help.openalex.org/data/works/citations/) links papers.
  Its lists can miss sources. A citation alone does not show agreement.
  You can set [`OPENALEX_API_KEY`](https://help.openalex.org/api/authentication/) for a higher limit.
- [Crossref](https://www.crossref.org/documentation/retrieve-metadata/rest-api/)
  has records from publishers. Some DOIs are in other libraries.
  You can set `CROSSREF_MAILTO` to share a contact email with Crossref.

Set these optional values in the server environment. Keep keys out of Git.
Search sends your words to the libraries you select. Other online tools send paper IDs.
The server does not download PDFs or save a search history. The key check runs locally.
Your AI app may keep a copy of the chat.

## Run the tests

After you install the project, run these commands from the project folder.

```sh
uv pip install --group dev
uv run --no-sync python -m unittest discover -s tests -v
uv run --no-sync ruff check src tests
```

The tests use sample API replies. They also start a local MCP client and server.
If you have `pdflatex` and `bibtex`, one test builds a PDF.
After you change the source, run `uv pip install --reinstall-package mcp-papergraph .` again.

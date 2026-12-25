# PaperGraph

Find a paper, see who cites it, and get a reference for LaTeX.

PaperGraph is a small [MCP](https://modelcontextprotocol.io/) server. It runs on your
computer. Search arXiv, OpenAlex and Crossref. For astronomy, you can also
use NASA ADS. You can also compare local PDFs and check a list of references
before you submit a paper.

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

To test the connection, run `uv run --no-sync mcp-papergraph --check`.
This sends a few public examples to the libraries. It skips NASA ADS if you
have no token. It prints one line per library and exits.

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

## Tools

| Tool | What you can do |
| --- | --- |
| `search_papers` | Search by topic or title. Set `with_bibtex` to `true` for ready-to-use entries. |
| `get_paper` | Read the title, authors, year, abstract and links when available. |
| `follow_citations` | Use `references` for papers the authors cite. Use `citations` for papers that cite them. |
| `shared_references` | Find sources that two papers both cite. |
| `cite_paper` | Get one BibTeX entry and a LaTeX command. You can choose the key. |
| `verify_references` | Check up to ten IDs and compare titles and years with library records. |
| `check_bibliography` | Paste LaTeX and BibTeX text. Find missing, unused and repeated keys. |

For online records, use a DOI, an arXiv ID, an OpenAlex work ID, an ADS bibcode or a link.
For example, use `10.7717/peerj.4375`, `2205.01833v2` or `W2741809807`.

### Read and compare local PDFs

This part is optional. Install [Poppler](https://poppler.freedesktop.org/) with
`pdftotext` and `pdftoppm`. Put the PDFs you want to share with your AI app in
one folder. Add `PAPERGRAPH_PDF_DIR` to the server settings and restart the app.

```json
{
  "mcpServers": {
    "papergraph": {
      "command": "/full/path/to/mcp-papergraph/.venv/bin/mcp-papergraph",
      "env": {"PAPERGRAPH_PDF_DIR": "/full/path/to/papers"}
    }
  }
}
```

| Tool | What you can do |
| --- | --- |
| `list_pdfs` | See the PDF file names in this folder. |
| `read_pdf` | Read a page and see section names and possible equation numbers. |
| `view_pdf_page` | See the page as an image. Check charts, tables and math. |
| `find_evidence` | Find passages by keyword in up to five files. |
| `compare_papers` | Make a Markdown table with passages from two to five files. |

Try this with your own papers.

> Compare the two papers on rotation period and sample size. For each number,
> show me the PDF page. If you cannot find a value, leave it blank.

Here are sample arguments for `compare_papers`. Replace the file names with
names from `list_pdfs`. Use keywords in the language of your papers.

```json
{
  "files": ["study-a.pdf", "study-b.pdf"],
  "topics": {
    "Period": "rotation period hours",
    "Sample": "sample observations transits"
  }
}
```

You can give up to six topics. The default topics use English words for
methods, data, results and limits. The table shows a short part of each match.
Read the full passage in `papers`. A match by itself does not prove a claim.

For a closer look, call `find_evidence` with `files` and a `query` such as
`rotation period`. Check `matched_terms` to see which words it found.
The search skips sections it sees as reference lists. Use
`include_references: true` to search them too.

Use the file name, `page` and `offset` with `read_pdf` to check the exact text.
Page 1 is the first page in the file. A cover can change the page numbers.
When a page ends with text like “Page 3 of 10”, `printed_page` gives that number.
On long pages, use `next_offset` to keep reading. Page numbers in the table
always refer to the PDF file.

The text tools read files up to 32 MiB, 200 pages and 2 MB of text.
A scan may need OCR first. Some headings, columns and equations may be hard
to read. Use `view_pdf_page` to check the original page in an app that supports images.

The PDF tools do not call any online library. They can only open files directly
in the folder you set. They skip hidden names and symbolic links. Your AI app
receives file names, text or page images when it calls these tools. Only put
papers you want it to see in that folder.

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

### Search NASA ADS

Get a token from [your ADS account](https://ui.adsabs.harvard.edu/user/settings/token).
Set `ADS_API_TOKEN` in the server environment. To search ADS, add `"ads"` to
`sources`. The default search uses arXiv, OpenAlex and Crossref.

For an [ADS query](https://ui.adsabs.harvard.edu/help/search/search-syntax), select ADS alone.

```json
{
  "query": "title:asteroid year:2020-2025",
  "sources": ["ads"],
  "with_bibtex": true
}
```

Use the `bibcode` from the result to get or cite the paper. To follow citations,
PaperGraph needs a DOI or an arXiv ID from the ADS record. It sends this ID to OpenAlex.

### Check your references

Ask your app to read your BibTeX entries and call `verify_references`.
Here is a test with a wrong year. The [arXiv record](https://arxiv.org/abs/2205.01833v2)
gives 2022, so the first item should say `review`.

```json
{
  "references": [
    {"key": "Priem2022", "paper_id": "2205.01833v2", "year": 2021},
    {"paper_id": "10.14454/qdd3-ps68"}
  ]
}
```

You can include a `title` and a `year` with each ID. The server sends only the ID
to the library. It compares the fields on your computer.

| Result | What it means |
| --- | --- |
| `found` | The ID has a record. You did not give a title or year. |
| `match` | The fields you gave match the record. |
| `review` | Check the differences or a warning from OpenAlex about a withdrawn paper. |
| `invalid_id` | Check the format of the ID. |
| `not_found` | The libraries we tried did not find the record. |
| `unavailable` | The check failed. Read the message and try again. |

The title check ignores case, extra spaces and BibTeX braces. A year can differ
between an online paper and a print copy. Only OpenAlex records include its
retraction flag. A match does not tell you if a paper supports a claim.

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
  has records from publishers.
  You can set `CROSSREF_MAILTO` to share a contact email with Crossref.
- If Crossref cannot find a DOI, PaperGraph tries
  [DataCite](https://support.datacite.org/docs/api-get-doi). This also works for
  data and software. An arXiv DOI goes straight to arXiv.
- [NASA ADS](https://github.com/adsabs/adsabs-dev-api) needs its own token.
  PaperGraph only sends this token to ADS.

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
If you have `pdflatex` and `bibtex`, one test builds a PDF. With Poppler and
`pdflatex`, another test creates two papers and compares them through MCP.
After you change the source, run `uv pip install --reinstall-package mcp-papergraph .` again.

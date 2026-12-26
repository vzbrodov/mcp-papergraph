[PaperGraph](../README.md) · [Setup](setup.md) · **Search** · [LaTeX](latex.md) · [Reviews](reviews.md) · [Manuscripts](manuscripts.md) · [Tools](tools.md)

# Find and read papers

- [Try it](#try-it)
- [Search and cite](#search-and-cite)
- [Find an author](#find-an-author)
- [Map citations](#map-citations)
- [Open a paper and cite a page](#open-a-paper-and-cite-a-page)
- [Read and compare local PDFs](#read-and-compare-local-pdfs)
- [Compare versions](#compare-versions)
- [Watch for new papers](#watch-for-new-papers)
- [Search NASA ADS](#search-nasa-ads)

Run terminal examples from the [local project folder](setup.md#quick-start) unless a step says otherwise.

## Try it

> Find five papers about asteroid light curves. Include BibTeX for each paper.
> Show me which version I would cite.

> Pick two papers from the list. Which sources do they both cite?

> Give me a LaTeX citation for arXiv:2205.01833v2. Use the key Priem2022.

The last example gives you `\cite{Priem2022}` and a [BibTeX entry](../examples/references.bib).
You can try the [LaTeX file](../examples/main.tex) and the BibTeX file in a new Overleaf project.
Upload both files and click **Recompile**. This example uses the
[OpenAlex paper by Priem, Piwowar and Orr](https://arxiv.org/abs/2205.01833v2).

## Search and cite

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

## Find an author

> Find Jason Priem in OpenAlex. Show me the profiles with their institutions
> and topics. Let me choose the person before you list their papers.

> For the profile I chose, find the five most cited papers about open data
> from 2020 to 2025. Give me BibTeX and links to the records.

1. Call `search_authors` with `query` set to a name, an OpenAlex author ID
   or an [ORCID iD](https://support.orcid.org/hc/en-us/articles/360006897674-Structure-of-the-ORCID-Identifier).
   You can paste an ORCID link. PaperGraph checks the last digit or X before
   it sends the ID to OpenAlex.
2. Check the name, topics and last known institutions. Two people can have
   the same name. [OpenAlex profiles](https://help.openalex.org/data/authors/)
   can mix papers by different people.
3. Give `author_papers` the `author_id` from the chosen profile. You can
   pass an ORCID directly if OpenAlex finds one profile with that primary
   ORCID. If there are several matches, use the OpenAlex author ID.

Here is an example with a sample ID. Replace `A123` with your result.

```json
{
  "author_id": "A123",
  "query": "open data",
  "from_year": 2020,
  "to_year": 2025,
  "sort": "most_cited",
  "limit": 5,
  "with_bibtex": true
}
```

Both years are included. You can leave out either year or the search words.
Sort by `newest` (default), `oldest` or `most_cited`. For more results from
either tool, use `next_page` as `page` and keep the same `limit`. If you
reach the first 10,000 results, narrow your search.

## Map citations

> Map the first two papers from my list. Which sources do both papers cite?
> Show me recent papers that cite them. Make a diagram and give me the
> titles and links for the shared sources.

This example uses made-up papers. The two dark blue papers both cite the
green paper on star rotation. Each arrow points to the paper being cited.

![Two papers share a source on star rotation. Two newer papers cite them.](../examples/citation-map.svg)

Pass one to five IDs in `paper_ids` to `map_papers`. You can use the
`openalex` field from `author_papers` or `search_papers`. The default
`limit` adds up to five references and up to five recent papers that cite
your papers. Set it to a number from 1 to 10. Shared references come first.

- `nodes` gives each paper's ID, title and link. `seed` marks your input
  papers. `edges` lists the links from each paper to the papers it cites.
- `shared_references` lists the IDs of sources on the map that at least
  two input papers cite. Use them with [`build_bibliography`](latex.md#cite-several-papers-at-once).
- Put `mermaid` in a Mermaid code block on GitHub. For an SVG, save `dot`
  as `map.dot` and run `dot -Tsvg map.dot -o map.svg` with [Graphviz](https://graphviz.org/).
- Check `warnings` for missing data. The map shows a sample of
  [OpenAlex links](https://help.openalex.org/data/works/citations/).
  OpenAlex can group an arXiv preprint and a journal article in one record.
  Read the text before you say that one paper supports another.

## Open a paper and cite a page

Try this in Codex or Claude with Poppler installed.

> Use PaperGraph to open arXiv:2205.01833v2. Where does the paper explain
> Canonical External IDs? Check the page, show me the link and give me
> the LaTeX and BibTeX. Use the key Priem2022.

Your app can also call `open_paper` after `search_papers`. Here are the
arguments for this example.

```json
{
  "paper_id": "2205.01833v2",
  "query": "Canonical External ID",
  "key": "Priem2022",
  "mode": "keyword"
}
```

Look for the passage on [PDF page 2](https://arxiv.org/pdf/2205.01833v2#page=2).
Put `citation.bibtex` in `references.bib`. Use the `latex` from the match,
such as `\cite[PDF p.~2]{Priem2022}`. If the file has a clear footer like
“Page 3 of 10”, the command uses the printed number instead. Check it before
you submit. The page link uses the PDF page number.

- For `status: ready`, pass `file` as `filename` to `read_pdf` or `view_pdf_page`.
  Use the `page` and `offset` from a match to check the text. You can also put
  the file in `files` for `find_evidence` or `compare_papers`.
- Leave out `query` to open a PDF without a search. An empty `matches` list
  means the search found no passage. `search_failed` means it could not run.
  Check `message` and try `view_pdf_page` for a scan.
- For `link_only`, open `url` yourself and check the version. For `unavailable`,
  the library has no open link. For `download_failed`, check the link and
  the error message. You can also use a local copy.

For an arXiv ID, PaperGraph asks arXiv for the exact version. For an ADS
record, it tries the arXiv ID first. For a DOI or OpenAlex ID, it checks
[open copies in OpenAlex](https://help.openalex.org/data/locations/).
It can read direct PDF links from ACL Anthology, Nature, Springer and PLOS
when OpenAlex marks the copy as open and published and the DOI matches the
link. It can also use a linked arXiv preprint. When it opens a preprint,
the citation is for that version. Check `retracted` and the citation notes.

Each call downloads at most one PDF. It skips redirects and
does not send library keys to PDF sites. The search inside the file runs
on your computer. The server keeps up to five PDFs in memory (64 MiB total).
Poppler reads a temporary copy. No file goes into your own PDF folder.
Open the paper again if the server restarts or removes the file from memory.

To test the full path with this example, run
`uv run --no-sync mcp-papergraph --check-pdf` from the basic setup folder.
This test needs the internet and `pdftotext`.

## Read and compare local PDFs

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
| `find_evidence` | Find passages by words or meaning in up to five files. |
| `compare_pdf_versions` | Compare an old draft and a new draft offline. |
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

Use `mode` with `open_paper`, `find_evidence` or `compare_papers`.

| Mode | When to use it |
| --- | --- |
| `auto` | Default. Uses hybrid search when the model is ready. Otherwise it uses keywords. |
| `keyword` | Find words, names or numbers. |
| `semantic` | Find similar ideas in English, even when the words differ. |
| `hybrid` | Combine both methods. Matches for numbers come first. |

Each file shows the mode it used. The model reads up to 256 tokens per passage.
For more than 512 passages in one file, `auto` uses keywords and gives a warning.
If you ask for the model directly, the server reports an error instead.
A higher `similarity` means that the text is closer to your question.
It does not tell you whether the paper agrees with it.

Use the file name, `page` and `offset` with `read_pdf` to check the exact text.
Page 1 is the first page in the file. A cover can change the page numbers.
When a page ends with text like “Page 3 of 10”, `printed_page` gives that number.
On long pages, use `next_offset` to keep reading. Page numbers in the table
always refer to the PDF file.

The text tools read files up to 32 MiB, 200 pages and 2 MB of text.
A scan may need OCR first. Some headings, columns and equations may be hard
to read. Use `view_pdf_page` to check the original page in an app that supports images.

These six tools work offline. They can read a file from `open_paper` or a PDF
directly in the folder you set. They skip hidden names and symbolic links. Your AI app
receives file names, text or page images when it calls these tools. Only put
papers you want it to see in that folder.

## Compare versions

> Check my Rotation watch in preview mode. For each updated paper,
> show the old and new results side by side. Give me a page link and
> a LaTeX citation for each version.

For an `updated` result from `check_watch`, pass `previous_id` and
`paper_id` to `compare_versions`. You can also give two IDs directly.
Use the same paper and put the older version first.

```json
{
  "previous_id": "2205.01833v1",
  "paper_id": "2205.01833v2",
  "focus": "numbers"
}
```

PaperGraph opens both PDFs. The `previous` and `current` records give
the file names for this session. When the source has enough data, each
record has its own `citation.bibtex`. Copy both entries to your `.bib`
file. Use `before.latex` and `after.latex` to cite the two pages.
Open `page_url` to check each page.

**Compare local drafts offline.** Put both PDFs in your
[PDF folder](setup.md#include-local-pdfs). Use `compare_pdf_versions` with
names from `list_pdfs` or files you already opened in this session.

```json
{"previous_file": "v1.pdf", "file": "v3.pdf"}
```

See the [sample report](../examples/versions/changes.md). The period
changes from 4.2 to 4.8 hours. The authors also change an equation
and add “do not” to their conclusion. The data are fictional. To try
it, build [v1.tex](../examples/versions/v1.tex) and
[v3.tex](../examples/versions/v3.tex) with `pdflatex`.

**Read the report.** Both tools need [Poppler](#read-and-compare-local-pdfs).
Each item in `changes` has a status of `added`, `removed` or `changed`.
Use `before` and `after` to see the text. A missing side is `null`.
Pass the file name as `filename` with `page` and `offset` to `read_pdf`.
The `markdown` field gives a report you can share.

| `focus` | What to look for |
| --- | --- |
| `all` | All edits. This is the default. |
| `numbers` | Added, removed or changed numbers. See `values` on each side. |
| `equations` | Lines that look like equations. Check the equation number when available. |
| `sections` | New, missing or renamed headings. |
| `conclusions` | Edits in a section called Conclusion or Conclusions. |
| `negation` | A change in the use of “no”, “not” or “never”. |

Use `next_offset` as `offset` for more results. Keep the same filter.
The default `limit` is 10 and the maximum is 20. `total` counts matches
for your filter. `counts` and `flag_counts` cover the full comparison.
One edit can have several flags.

PaperGraph skips sections called References or Bibliography unless you
set `include_references` to `true`. It compares up to 8,000 passages per
file. It ignores extra spaces and changes to section or equation numbers
alone. It can miss a heading or split a sentence at a page break. A number
can be a date or a citation. Figures and scanned pages can hide changes.
Check the math and the meaning on both pages with `view_pdf_page`.

## Watch for new papers

> Save an arXiv watch called Rotation for asteroid light curves.

> Check Rotation. Show me new papers and new versions in separate lists.
> Give me BibTeX for the two papers I choose.

A watch is a saved search. PaperGraph checks it when you ask. It does
not start a background service or send messages. The first check runs
when you save the watch. It remembers the current papers as a starting
point (`baseline`).

Here are three examples for `save_watch`. Use one at a time.

```json
{"name": "Rotation", "query": "asteroid light curves"}
```

```json
{"name": "Author", "author_id": "A123", "query": "open data"}
```

```json
{"name": "Preprints", "arxiv_ids": ["2205.01833v2"]}
```

- **Topic.** The default is arXiv. Add `"source": "openalex"` to use
  OpenAlex instead.
- **Author.** Replace `A123` with an ID from [`search_authors`](#find-an-author).
  You can also give a unique primary ORCID. PaperGraph saves the OpenAlex
  author ID. Leave out `query` to follow all topics for this author.
- **Preprints.** Give up to ten arXiv IDs or links. With a version like
  `v2`, the first check already tells you if a newer version is available.
  Future checks look for the latest version of each paper.

Use `check_watch` with `{"name": "Rotation", "preview": true}` to leave
changes unread. Leave out `preview` to mark them as seen. If the library
fails, the last successful check stays in place.

The `changes` list has two kinds of results. `new` means the watch has
not seen this paper before. It can be an older paper that just entered
the search results. `updated` means an arXiv version went up. Compare
`previous_id` with `paper_id`. Send up to ten IDs from `paper_ids` to
[`build_bibliography`](latex.md#cite-several-papers-at-once) or up to five to
[`literature_review`](reviews.md#prepare-a-literature-review).

For topics and authors, each check reads at most 20 papers. The
[arXiv API](https://info.arxiv.org/help/api/user-manual.html) sorts by
last update. [OpenAlex](https://help.openalex.org/api/sorting/) sorts
by publication date. A busy search can miss papers between checks. If
`window_full` is true, use a narrower topic or check more often. Track
important preprints by ID so they stay on the list.

**Check from a terminal.** In the project folder, use the basic setup
to run one of these commands.

```sh
uv run --no-sync papergraph-watch --name Rotation --preview
uv run --no-sync papergraph-watch --all --json
```

For the search version, use `.venv-semantic/bin/papergraph-watch` or
`.venv-semantic\Scripts\papergraph-watch.exe` on Windows. For a daily
check, you can run the command with your own task scheduler. Use the full
path to the command. Avoid running two arXiv checks at the same time.
The command prints results and exits with code 1 if any check failed.
Use `--preview` if you want to see the same changes later in your AI app.

**Local data.** PaperGraph stores the search settings, check time, paper IDs
and version numbers in `~/.papergraph/watches.sqlite3`. It does
not store PDFs or API keys there. Apps using the same folder share the
watches. To keep lists separate, set `PAPERGRAPH_WATCH_DIR` to an absolute
folder path in the server environment. Use the same setting in the terminal.
`list_watches` and `remove_watch` work offline. Removing a watch also removes
its history. To change a search, use a new name or remove the old one first.

## Search NASA ADS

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

[PaperGraph](../README.md) · [Setup](setup.md) · [Search](search.md) · **LaTeX** · [Reviews](reviews.md) · [Manuscripts](manuscripts.md) · [Tools](tools.md)

# Citations and LaTeX

- [Add a citation to LaTeX](#add-a-citation-to-latex)
- [Cite several papers at once](#cite-several-papers-at-once)
- [Check your references](#check-your-references)
- [Find missing citations](#find-missing-citations)
- [Check a LaTeX project](#check-a-latex-project)
- [Check a draft before submission](#check-a-draft-before-submission)
- [Check the claims in a draft](#check-the-claims-in-a-draft)

Run terminal examples from the [local project folder](setup.md#quick-start) unless a step says otherwise.

## Add a citation to LaTeX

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

## Cite several papers at once

> Use PaperGraph to cite arXiv:2205.01833v2 and DOI 10.7717/peerj.4375.
> Check my references.bib first. Keep the keys I already use. Show me
> the new entries and one LaTeX command for both papers.

Give `build_bibliography` one to ten IDs. You can mix online IDs with
`citation_id` values from `search_zotero`, such as `zotero:ABCD2345`.
Put Zotero IDs first if you want their saved keys for new entries.

Here is a small example. The first two IDs point to the same preprint.

```json
{
  "paper_ids": ["2205.01833v2", "https://arxiv.org/abs/2205.01833v2", "10.7717/peerj.4375"],
  "bibtex": "@misc{Priem2022, eprint={2205.01833v2}}",
  "latex": "See also \\cite{Priem2022}."
}
```

1. Pass the **full text** of your current `.bib` file as `bibtex`.
   If you start a new file, leave it out. You can also pass the text of
   your draft as `latex` to keep missing keys free.
2. Check `results` in input order. The first item has `index` 1. In the
   example, PaperGraph reuses `Priem2022` and skips the repeated ID.
3. Add `append_bibtex` to `references.bib`. Paste `latex` into your draft.
   If you need to set up BibTeX, put `setup` before `\end{document}`.
   See the [LaTeX example](../examples/main.tex).

| Status | What it means |
| --- | --- |
| `added` | This is a new entry. If a key is taken, the tool adds a number. |
| `reused` | Your file already has a matching entry. |
| `duplicate` | An earlier item in this list has the same entry. See `same_as`. |
| `review` | Check the record. A key, title or ID may conflict, or OpenAlex may mark the paper as retracted. |
| `error` | Check the ID, library connection or record details. |

The LaTeX command skips `review` and `error` items. Check the notes and
the version of each paper. A journal DOI and an arXiv preprint can give
two entries. Different arXiv versions also stay separate. Use simple BibTeX
fields. The tool does not run LaTeX or expand BibTeX macros.

PaperGraph leaves your files unchanged. It sends only public IDs to online
libraries. For a local list, use only Zotero IDs. The tool reads each
Zotero record without opening its notes or PDFs. It uses the ID in each
entry to find matches. For a record with no ID, it checks the BibTeX fields.

## Check your references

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

## Find missing citations

Try this in Codex or Claude with Poppler installed.

> Read main.tex and references.bib. Find claims that may need a source.
> Search by topic, check the exact PDF page and show the evidence.
> Suggest edits for both files. Reuse existing keys. Leave the files unchanged.

1. Call `find_citation_gaps` with `latex`. It runs offline. It looks for
   mentions of earlier work, numbers and general claims in English. It skips
   sentences with citations and most statements about your own results.
   Use `all_sentences: true` for a wider scan or other languages.
2. For each gap, check the line and the suggested search words. Call
   `suggest_citations` with the same `latex`, your `bibtex` and the
   `insert_at` from the gap. Set `query` to short public search terms.
   Search checks up to two online results by default. Use `limit` for one
   to three. You can choose `sources` as in `search_papers`.
3. Read the passages and check the page, units and version. Use `read_pdf`
   with the file, page and offset. A word match can still be misleading.
   Choose at most one edit per gap. If you cannot confirm the claim, leave
   the gap open.

**Private drafts** — leave out `query` and give `pdfs` to stay offline.
You can map up to five BibTeX keys to local files. When you give `query`,
the server sends those words to the selected libraries. Your AI app can
see both input texts.

For a local test, use the [sample source](../examples/audit/source.tex) from the
[offline example](#run-a-full-check-in-the-terminal). Put `source.pdf` in
your shared PDF folder. Here is a complete call to `suggest_citations` for
one sentence from [the draft](../examples/audit/uncited.tex).

```json
{
  "latex": "The sample included 17 stars.",
  "bibtex": "@misc{Survey, title={Star survey}}",
  "insert_at": 28,
  "pdfs": {"Survey": "source.pdf"}
}
```

The source gives 17 stars on PDF page 2. In this case the key already
exists, so `edit.append_bibtex` is null. The proposed sentence reads

```tex
The sample included 17 stars~\cite[PDF p.~2]{Survey}.
```

For a new source, add `edit.append_bibtex` to the bibliography. Replace
`edit.before` with `edit.after` at `gap.start`. Both offsets count characters
from zero in the original text. Scan again if the draft changes. PaperGraph
never writes these files. After a change, use `audit_citations` to check it.

**Limits** — the scan is a first pass over plain sentences. It skips many
LaTeX commands, formulas and code blocks. It can miss a claim or flag a
sentence that needs no source. The server can show a paper without an edit
if the PDF is unavailable, the match is weak or it finds a possible conflict.

## Check a LaTeX project

If your paper has several chapters, start with the main TeX file.
Try this command from the PaperGraph folder after setup.

```sh
uv run --no-sync papergraph-check examples/project/main.tex
```

PaperGraph follows the files in the project and prints a Markdown report.
Add `--json` for the full data or `--online` to check library records and
look for open PDFs. If you give a second file, such as `references.bib`,
the command checks [only that pair of files](#check-a-draft-before-submission).

**In Codex or Claude**, ask your app to do this.

> Use check_project on main.tex. Check all pages of results offline.
> Show each problem with the chapter name and line number. If two files
> use the same BibTeX key for different papers, show both entries.

You can pass the text in `files` without giving the server a folder.
Include every file the project needs. PaperGraph only uses this map for
the TeX and BibTeX files, even if a project folder is set.

```json
{
  "main_file": "main.tex",
  "files": {
    "main.tex": "\\input{chapters/data}\n\\bibliography{refs}",
    "chapters/data.tex": "The sample included 17 stars \\cite{Survey}.",
    "refs.bib": "@misc{Survey, title={Star survey}, year={2024}}"
  }
}
```

**For a large project**, share its folder at setup. Choose one command.
If you already connected the server, [change the setup](setup.md#check-or-change-your-setup) first.

```sh
uv run setup_mcp.py codex --tex-dir "/path/to/thesis"
uv run setup_mcp.py claude --tex-dir "/path/to/thesis"
uv run setup_mcp.py desktop --tex-dir "/path/to/thesis"
```

This sets `PAPERGRAPH_TEX_DIR`. Your app can now call `check_project`
with just `{"main_file": "main.tex"}`. It can ask the server to read
other TeX and BibTeX files under this folder too. Choose only a folder
you want to share. Access is off by default. Use `--pdf-dir` separately
for [source PDFs](setup.md#include-local-pdfs).

**Read the results.** The [sample report](../examples/project/report.md)
shows a difference between 18 stars in [a chapter](../examples/project/chapters/count.tex)
and 17 in the source. The data are fictional. To repeat the PDF check,
install Poppler and pdfLaTeX and run these commands.

```sh
mkdir -p dist
pdflatex -no-shell-escape -output-directory=dist examples/audit/source.tex
uv run --no-sync papergraph-check examples/project/main.tex --pdf-dir dist --pdf Survey=source.pdf --mode keyword
```

- `tex_file` and `line` point to the citation or sentence in the original file.
  `bib_locations` gives up to ten matching entries and their lines.
- `file` in a claim is the source PDF. Use it with `page` and `offset`
  from the evidence to call `read_pdf`.
- For a possible citation gap, `insert_at` refers to the text in `tex_file`.
  It is absent if the sentence crosses file boundaries.
- The MCP tool returns up to five checks per call. Use `next_offset` as
  `offset` until it is null. Keep the same files and options.

**What the reader follows.** Use `\input`, `\include`, `\bibliography{a,b}`
or `\addbibresource{refs.bib}` with plain file names. Paths start at the
project folder, even inside a chapter. The terminal uses the folder of
the main file. Use forward slashes. Hidden files, links and paths outside
the project are blocked. A missing file or an input cycle stops the check.

PaperGraph reads UTF-8 files. It does not run TeX, expand macros or evaluate
conditions. It lists chapters skipped by `\includeonly`. Check the full
project before removing an unused entry. The limits are 100 files, 2 MB of
source text, 20 levels, 250 TeX file reads and one million characters after
joining files. In `files`, each text can have up to 300,000 characters.

## Check a draft before submission

Try this in Codex or Claude.

> Read main.tex and references.bib. Run check_submission on every page
> of results. Use Survey.pdf for the key Survey. Stay offline. List broken
> keys first, then show claims that need review. Give the line, source and
> page for each finding. Tell me what you could not check. Keep my files unchanged.

Your app passes the text of both files to PaperGraph. Here is a small example.

```json
{
  "latex": "The sample included 18 stars \\cite{Survey}.",
  "bibtex": "@misc{Survey, title={Star survey}, year={2024}}",
  "pdfs": {"Survey": "source.pdf"}
}
```

The default is **offline**. Put PDFs in your [PDF folder](setup.md#include-local-pdfs)
or use files from the current session. The app can see your draft and the
results. For a local check without an AI app, use the terminal command below.

For an **online** check, ask the app to set `online` to `true`. PaperGraph
sends paper IDs to libraries. It keeps the draft text out of library requests.
It checks the title and year at the first use of each key and tries to find
an open PDF for claims with no local copy. A journal DOI takes priority over
a preprint. For an arXiv ID, the tool checks for a newer version. If it finds
one, pass the two IDs in `compare_versions` to [compare versions](search.md#compare-versions).
Check the result before you update your entry. A newer paper may change the claim.

**Read the report.** Each row has one main level and a list of `issues`.
A sentence with two citation keys has two checks. Read all the issues in a row.

| Level | What to do |
| --- | --- |
| `fix` | Add a missing entry or fix a duplicate key. |
| `review` | Check a possible conflict, a missing citation, an unused entry or a warning about a source. |
| `unchecked` | Supply a PDF, check the ID or retry a library request. |
| `matched` | Read the passage in context. Matching text alone cannot prove a claim. |

The MCP tool returns up to five checks at a time. Set `offset` to
`next_offset` until it is null. Keep the input files and settings the same.
`counts` and `claims_with_evidence` cover this page. `total` covers the draft.
For a possible [citation gap](#find-missing-citations), use `insert_at` to
review a suggested edit. For a claim, open `file` at the `page` and `offset`
in its evidence with `read_pdf`. The tool reads common LaTeX commands.
It does not run TeX or follow `\input`. The gap check looks for English sentences.

**Check the whole draft in a terminal.** Run these commands in the project
folder after setup. The first command writes a Markdown report. The second
one checks online records and saves all the evidence as JSON.

```sh
uv run --no-sync papergraph-check main.tex references.bib > report.md
uv run --no-sync papergraph-check main.tex references.bib --online --json > report.json
```

Add `--fail-on-fix` to exit with code 3 after printing a report with missing
or duplicate keys. Other findings still need a reader.

To try the [sample report](../examples/submission/report.md), use pdfLaTeX
and Poppler. The [draft](../examples/submission/draft.tex) and the
[source](../examples/audit/source.tex) use fictional data.

```sh
mkdir -p dist
pdflatex -no-shell-escape -output-directory=dist examples/audit/source.tex
uv run --no-sync papergraph-check examples/submission/draft.tex examples/submission/references.bib --pdf-dir dist --pdf Survey=source.pdf --mode keyword
```

## Check the claims in a draft

In Codex or Claude, open the folder with your draft and ask the app to do this.

> Read main.tex and references.bib. Use PaperGraph to check every citation.
> Read the passages in context. For each line and key, say if the source
> supports the claim, contradicts it or leaves it unclear. Give the page and
> a short reason. Point out missing sources. Leave my files unchanged.

Your app reads the files and passes the text to `audit_citations`. The tool
returns one row per citation key in each sentence, in file order. It checks
up to five rows at a time. Keep the same input and set `offset` to `next_offset`
until it is null. Each input text can have up to 300,000 characters.

By default the tool looks for an open PDF using the DOI, arXiv eprint,
ADS bibcode or a known link in the BibTeX entry. It sends only IDs to the
libraries. Your AI app sees the draft and the results. The server ignores
file paths in BibTeX. To use your own copy, map a key to a file from
`list_pdfs` or `open_paper`. Set `fetch_open` to `false` to stay offline.

```json
{
  "latex": "The sample included 18 stars \\cite{Survey}.",
  "bibtex": "@misc{Survey, title={Star survey}}",
  "pdfs": {"Survey": "source.pdf"},
  "fetch_open": false
}
```

| Result | What to check |
| --- | --- |
| `possible_conflict` | The wording is the same except for numbers or a word like “not”. Compare both sentences. |
| `same_text` | A passage has the same words. Check the context and whether you need quotation marks. |
| `needs_review` | Read the related passages and any warnings about the title, version or page. |
| `no_passage` | The search found no passage. Try other words or check the page image. |
| `missing_key`, `duplicate_key`, `missing_id` | Fix the entry or give a PDF for a key with no ID. |
| `offline`, `unavailable` | The tool could not check the source. |
| `check_sentence` | Check the text around the citation. It was empty, too long or had no search terms. |

The tool finds passages and flags simple differences. Your AI app makes the
final comparison. A similar sentence can describe a different group or test.
Missing evidence leaves the claim unclear. Check `line`, `claim` and `key`,
then use `file`, `page` and `offset` with `read_pdf`. Check local file mappings
yourself. A local file name does not prove which paper it contains.

The tool reads common commands like `\cite`, `\citep`, `\citet` and `\parencite`.
It skips `\nocite`, comments and common code blocks. It uses sentence breaks
to find claims. Abbreviations, math, custom commands and several claims in
one sentence can confuse it. It does not run TeX, follow `\input` or expand
BibTeX macros. Check each included file separately.

### Run a full check in the terminal

After basic setup, run this from the project folder. It checks all rows
and prints one JSON report. The report can contain private draft text.

```sh
uv run --no-sync papergraph-audit main.tex references.bib > report.json
```

Try the [offline example](../examples/audit) with Poppler and pdfLaTeX.

```sh
mkdir -p dist
pdflatex -no-shell-escape -output-directory=dist examples/audit/source.tex
uv run --no-sync papergraph-audit examples/audit/draft.tex examples/audit/references.bib --offline --pdf-dir dist --pdf Survey=source.pdf
```

The example has one text match and two possible conflicts on PDF page 2.
The draft changes 17 to 18 and drops the word “not”. You can repeat `--pdf`
for other keys. Choose `--mode keyword` for a search by words only.

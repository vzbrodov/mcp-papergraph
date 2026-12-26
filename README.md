# PaperGraph

Find a paper, open its PDF and cite the exact page in LaTeX.

PaperGraph is a small [MCP](https://modelcontextprotocol.io/) server. It runs on your
computer. Search arXiv, OpenAlex, Crossref and NASA ADS.
[Watch for new papers](#watch-for-new-papers), [compare versions](#compare-versions),
[find an author](#find-an-author),
[map citations](#map-citations) or
[search your Zotero library](#use-your-zotero-library).
[Compare your idea with earlier work](#compare-an-idea-with-earlier-work),
[screen papers for a systematic review](#screen-papers-for-a-systematic-review),
[compare two reviewers’ decisions](#compare-two-independent-reviews),
[extract study data from PDFs](#extract-study-data-from-pdfs),
[run a meta-analysis](#run-a-meta-analysis),
[check sensitivity and funnel asymmetry](#check-sensitivity-and-funnel-asymmetry),
[draft a review article in LaTeX](#draft-a-review-article-in-latex),
[review an edited article](#review-an-edited-article),
[revise a reviewed article](#revise-a-reviewed-article),
[prepare a journal package](#prepare-a-journal-package),
[prepare a literature review](#prepare-a-literature-review) and
[build a bibliography](#cite-several-papers-at-once) as you write.
[Check a LaTeX project](#check-a-latex-project),
[review a draft before submission](#check-a-draft-before-submission),
[find missing citations](#find-missing-citations) or
[check claims in a draft](#check-the-claims-in-a-draft).

## Quick start

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and your AI app.
If you already have the project, open a terminal in its folder and pick **one** command.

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
ask your app to [find a passage and cite it](#open-a-paper-and-cite-a-page).
You can use this with the basic setup. You do not need a PDF folder.

### Use your Zotero library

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
  [`build_bibliography`](#cite-several-papers-at-once) to cite several results.
- Pass `item_key` to `open_zotero_item`. It returns the abstract, PDF list,
  BibTeX and a LaTeX command when available. It checks the Zotero citation
  key first, then `Citation Key:` in `Extra`. If both are empty, it uses
  `Zotero` plus the item key. It does not save this key in Zotero.
  Check the entry before use. Some item types use `@misc`.
- Set `include_notes` to `true` to read notes attached to the paper. Each
  preview has up to 1,500 characters. The tool skips notes by default.
- Set `with_pdf` to `true` to open one stored PDF. If there are several,
  choose an `attachment_key` from the list. Pass `file` to `read_pdf` or
  `find_evidence`. For a [local draft check](#check-the-claims-in-a-draft),
  pass `pdfs` to `audit_citations` and set `fetch_open` to `false`.

For PDFs, install [Poppler](https://poppler.freedesktop.org/) and open the
attachment in Zotero once to make sure it is on your computer. PaperGraph
reads stored copies in `~/Zotero/storage`. It skips linked files and group
libraries. If you moved your [Zotero data folder](https://www.zotero.org/support/zotero_data),
add `--zotero-storage "/path/to/Zotero/storage"` to setup. You do not need
`--pdf-dir` for Zotero.

### Include local PDFs

Add `--pdf-dir` to the setup command **when you first connect**. For example, on
macOS or Linux, if your papers are in a folder called `Papers` in your home folder, run

```sh
uv run setup_mcp.py codex --pdf-dir "$HOME/Papers"
```

Only pick a folder you want to share with your app. See [PDF tools](#read-and-compare-local-pdfs)
for Poppler and examples. You can leave out this option for online search and BibTeX.

### Search PDFs by meaning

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

### Connect from GitHub without a local project folder

If you have Git and uv, you can use the basic version on GitHub directly.
Pick **one** command. The first start needs internet access.

**Codex**

```sh
codex mcp add papergraph -- uvx --from git+https://github.com/vzbrodov/mcp-papergraph mcp-papergraph
```

**Claude Code**

```sh
claude mcp add --transport stdio --scope user papergraph -- uvx --from git+https://github.com/vzbrodov/mcp-papergraph mcp-papergraph
```

### Check or change your setup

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

## Try it

> Find five papers about asteroid light curves. Include BibTeX for each paper.
> Show me which version I would cite.

> Pick two papers from the list. Which sources do they both cite?

> Give me a LaTeX citation for arXiv:2205.01833v2. Use the key Priem2022.

The last example gives you `\cite{Priem2022}` and a [BibTeX entry](examples/references.bib).
You can try the [LaTeX file](examples/main.tex) and the BibTeX file in a new Overleaf project.
Upload both files and click **Recompile**. This example uses the
[OpenAlex paper by Priem, Piwowar and Orr](https://arxiv.org/abs/2205.01833v2).

## Tools

| Tool | What you can do |
| --- | --- |
| `list_zotero_collections` | See the collections in My Library. |
| `search_zotero` | Find saved papers by title, author, year, collection or tag. |
| `open_zotero_item` | Get a citation, read notes or open a stored PDF. |
| `search_papers` | Search by topic or title. Set `with_bibtex` to `true` for ready-to-use entries. |
| `save_watch` | Save a search for a topic, an author or a list of preprints. |
| `list_watches` | See your saved searches and when you last checked them. |
| `check_watch` | Find new papers and new arXiv versions. |
| `compare_versions` | Compare two arXiv versions. Get page links, BibTeX and LaTeX. |
| `remove_watch` | Delete one saved search and its local history. |
| `search_authors` | Find people by name, ORCID or OpenAlex author ID. |
| `author_papers` | Filter one author's papers by year or topic. Get BibTeX if needed. |
| `check_novelty` | Compare a hypothesis and results with papers. Find questions to follow up. |
| `search_review_records` | Save a batch of library records with duplicates and a search log. |
| `systematic_review` | Check criteria offline. Record decisions and get a CSV table and flow diagram. |
| `reconcile_reviews` | Compare two reviewers’ decisions offline and apply agreed resolutions. |
| `extract_study_data` | Find sample sizes, methods, results and labelled statistics in PDFs. Review the evidence and export accepted rows. |
| `meta_analysis` | Pool independent estimates offline. Get study weights, 95% intervals, heterogeneity statistics and an SVG forest plot. |
| `meta_diagnostics` | Refit after omitting each study, draw a funnel plot and check for small-study effects. |
| `draft_review_article` | Turn a completed review and a meta-analysis into an editable LaTeX draft with figures and references. |
| `peer_review_article` | Recalculate results, flag possible overclaims and locate passages for PRISMA 2020 review. |
| `revise_review_article` | Correct recognized discrepancies and return both versions, a patch and a repeat review. |
| `prepare_submission_package` | Format a journal copy, prepare a cover letter and list remaining author checks. |
| `literature_review` | Compare up to five papers by topic. Get passages, page numbers and LaTeX notes. |
| `map_papers` | See which papers cite each other. Get a diagram for GitHub or Graphviz. |
| `open_paper` | Open one paper by ID. Add a question to get passages, page links and LaTeX. |
| `get_paper` | Read the title, authors, year, abstract and links when available. |
| `follow_citations` | Use `references` for papers the authors cite. Use `citations` for papers that cite them. |
| `shared_references` | Find sources that two papers both cite. |
| `cite_paper` | Get one BibTeX entry and a LaTeX command. You can choose the key. |
| `build_bibliography` | Cite up to ten papers together. Get only the new BibTeX entries. |
| `verify_references` | Check up to ten IDs and compare titles and years with library records. |
| `find_citation_gaps` | Find sentences that may need a source. |
| `suggest_citations` | Check possible sources and suggest changes for LaTeX and BibTeX. |
| `check_project` | Follow chapters and several BibTeX files. See file names and line numbers. |
| `check_submission` | Check a draft, its sources and its bibliography in one report. |
| `audit_citations` | Find passages for each claim in a draft. Flag changes in numbers or wording. |
| `check_bibliography` | Paste LaTeX and BibTeX text. Find missing, unused and repeated keys. |

For online records, use a DOI, an arXiv ID, an OpenAlex work ID, an ADS bibcode or a link.
For example, use `10.7717/peerj.4375`, `2205.01833v2` or `W2741809807`.

### Compare an idea with earlier work

Try this in Codex or Claude.

> Use check_novelty to compare my hypothesis and results with the two
> papers I selected. Show me which paper to read first. Quote the relevant
> sentences with page numbers. List the questions the authors left open.
> Tell me what you could not check.

Give `hypothesis` as one sentence. You can add up to four named statements
in `results`. Use at least two different topic words in each statement.
Use up to 600 characters per statement. Choose **one** way to find papers.

- `query` sends public search terms to arXiv, OpenAlex and Crossref by
  default. Use `sources` to choose libraries. The default `limit` is three
  papers and the maximum is five.
- `paper_ids` checks up to five selected records. You can include
  [Zotero](#use-your-zotero-library) IDs such as `zotero:ABCD1234`.
- `pdfs` checks up to five PDFs offline. Use your BibTeX keys as names.

```json
{
  "hypothesis": "Cloud cover did reduce the nightly cooling rate.",
  "results": {"Sample": "The team recorded 17 clear nights."},
  "query": "cloud cover cooling rate",
  "sources": ["arxiv", "openalex"]
}
```

**Keep private work out of the search.** Your app sees the input.
PaperGraph compares the statements locally. Online libraries receive the
public query and paper IDs. Only use words you want to share in `query`.
The suggested `search_terms` may contain private words from your draft.
Review them before you try another search.

**Read the results.** Start with `read_first`. It puts sources with more
close matches first. Check `papers` for missing PDFs, duplicate files and
records marked as retracted. Check `errors` for library failures.
Each item in `checks` compares one statement with the selected sources.

| Status | What it means |
| --- | --- |
| `close_wording` | At least one passage uses the same words or differs only in numbers or negation. |
| `related_only` | Some terms or meanings are similar. Read the passage to check the link. |
| `no_close_match` | PaperGraph read at least one source and found no close passage for this statement. |
| `unassessed` | No source text was available to check this statement. |

The tool checks up to four leading passages per statement and source.
It shows one match per source. For a word match, a sentence must share
at least two topic words and at least half the topic words in the statement.
[Search by meaning](#search-pdfs-by-meaning) can also find a related passage.
Matching words alone cannot tell you if the authors agree.

Use `file` from the paper and `page` and `offset` from the match with `read_pdf`.
When a PDF is missing or unreadable, PaperGraph can use the first 12,000
characters of a record's abstract. An `abstract` match has no page number.
The `latex` notes use page citations for PDFs and regular citations for
abstracts. For local PDFs, keep your own `.bib` file. For library records,
check the returned `bibtex` entries before use.

`open_questions` lists up to two sentences per source with English phrases
such as “future work” or “remains unknown”. The tool shows other papers
on that topic in `compare_with`. Check later work to see if someone
answered the question. **A missing match does not prove novelty.**

**Try the offline example.** Two fictional studies report 17 and 23 clear
nights. They used different sites. See the [report](examples/novelty/report.md)
and [LaTeX notes](examples/novelty/notes.tex). With pdfLaTeX and Poppler,
make the two PDFs in your [PDF folder](#include-local-pdfs). If you use
`dist` as the folder, run these commands in the PaperGraph folder.

```sh
mkdir -p dist
pdflatex -no-shell-escape -output-directory=dist examples/novelty/coast.tex
pdflatex -no-shell-escape -output-directory=dist examples/novelty/hill.tex
```

Pass the [sample input](examples/novelty/request.json) to `check_novelty`.
To build the notes in Overleaf, upload `main.tex`, `notes.tex` and
`references.bib` from the [example folder](examples/novelty).

### Screen papers for a systematic review

Try this in Codex or Claude.

> Use search_review_records to find papers about nightly cooling and cloud
> cover. Save the search result. Use systematic_review to flag simulations
> and papers before 2020. Show me the duplicate records. Leave decisions
> pending until I review the papers.

**1. Collect records.** Give `search_review_records` a public query.
The tool keeps one row for each record returned by a library.

```json
{"query": "nightly cooling cloud cover", "sources": ["openalex", "crossref"], "limit": 5}
```

Save the whole result as `dataset`. It contains `records` and a `search`
log with the UTC time, query, sources and limits. The default is five
results per library, with a maximum of 20. Check `search.errors` for failed
requests and `search.at_limit` for libraries that may have more results.
This is a small batch. A full review may need more searches and other sources.

**2. Screen the saved records.** Pass `dataset` and `criteria` to
`systematic_review`. You can also pass `bibtex` with the text of a .bib file
instead of `dataset`. This step works offline. It accepts up to 200 records.
Your app sees the data you give it.

```json
{
  "dataset": {
    "records": [
      {"paper_id": "local:lake", "source": "Field Index", "title": "Cloud cover near a lake", "year": 2022}
    ]
  },
  "criteria": {"include": ["cloud cover"], "exclude": ["simulation"], "from_year": 2020},
  "decisions": {"local:lake": {"action": "exclude_full_text", "reason": "No field measurements"}}
}
```

The example uses fictional data. Each phrase in `include` should appear
in a title or abstract. A phrase in `exclude` adds a warning. The check
ignores case and punctuation. Year limits include both `from_year` and
`to_year`. Missing text, a retraction flag and different years also need
review. **Flags never add or remove a paper.** Read the text before deciding.

Records with the same ID share a row in `rows`. A DOI link and its plain
DOI count as one ID. Different arXiv versions stay separate. Check similar
titles yourself. Use `local:` with a unique name for a record without an ID.
Keep your input file fixed so that local IDs stay the same.

**3. Record decisions.** Use the ID in `rows` as the key in `decisions`.
Leave out a key to keep it pending. Each action gives the current stage.

| Action | What it means |
| --- | --- |
| `duplicate` | The same report has another ID. Put the ID to keep in `duplicate_of`. |
| `exclude_screening` | You removed the record after reading the title or abstract. Give one `reason`. |
| `seek_full_text` | You are looking for the full paper. |
| `not_retrieved` | You could not get the full paper. |
| `assess_full_text` | You have the full paper and the final decision is pending. |
| `exclude_full_text` | You read the full paper and left it out. Give one `reason`. |
| `include` | You read the paper and included it. Give a `study_id`. |

Two papers can report on one study. Give both the same `study_id` and
keep both reports. The [example](examples/screening/review.json) has nine
records, two duplicates and three included reports from two studies.
See the [selection table](examples/screening/selection.csv) and
[report with the flow diagram](examples/screening/report.md).

**4. Edit a spreadsheet or export a report.** For the terminal workflow,
start with your BibTeX file. Edit the criteria in `review.json`. Then
export the rows to CSV.

```sh
uv run --no-sync papergraph-screen references.bib --format input > review.json
uv run --no-sync papergraph-screen review.json --format csv > decisions.csv
```

Edit only `action`, `reason`, `study_id` and `duplicate_of`. Keep every row,
the original header and all automatic duplicates marked `Same ID`.
You can sort the whole table. Save a UTF-8 CSV with commas. Pass the
complete table as `decisions_csv` in MCP or use `--decisions` below.
The table replaces the decisions in the JSON file.

```sh
uv run --no-sync papergraph-screen review.json --decisions decisions.csv --format input > reviewed.json
uv run --no-sync papergraph-screen reviewed.json > report.md
uv run --no-sync papergraph-screen reviewed.json --format dot > selection.dot
dot -Tpdf selection.dot -o selection.pdf
```

The last command needs [Graphviz](https://graphviz.org/). You can also
export `mermaid` or `json`. The CSV keeps all original records. The report
lists each retained ID once. Use `paper_ids` in small groups with
`build_bibliography` or `literature_review`. Local IDs stay in `included_ids`.
For BibTeX input, see `included_bib_keys`.

The flow adapts the [PRISMA 2020 diagram](https://www.prisma-statement.org/prisma-2020-flow-diagram)
for new reviews using library searches. Credit goes to Page et al.,
[BMJ 2021, 372:n71](https://doi.org/10.1136/bmj.n71), under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). PaperGraph changes
the layout and shows pending decisions. It counts one report per retained ID.
See [item 16a](https://pmc.ncbi.nlm.nih.gov/articles/PMC8005925/) for reporting
guidance. Check the scope, counts and reasons before you publish.

### Compare two independent reviews

Give each reviewer a separate copy of the same **blank** screening CSV,
the same criteria and access to the papers. Keep the completed tables
separate until both reviewers have finished. PaperGraph compares the files
you give it. It does not control access or verify who filled them in.

Ask your MCP client to use `reconcile_reviews` with the original `dataset`
or `bibtex`, the shared `criteria` and both tables as `reviewer_a` and
`reviewer_b`. Each reviewer input can also be a map of decisions by ID.

> Compare the two reviews. Show me where the decisions differ and which
> papers still need a second opinion. Leave all disagreements open until
> I give you the agreed decisions.

In the terminal, try the [example folder](examples/screening).
The existing `selection.csv` is reviewer A's table. The second reviewer
used [reviewer-b.csv](examples/screening/reviewer-b.csv).

```sh
cd examples/screening
uv run --no-sync papergraph-screen review.json --reviewers selection.csv reviewer-b.csv --format conflicts > conflicts.csv
```

The two tables replace any decisions in `review.json`. The example has
nine records and eight unique IDs. Both reviewers agreed on five IDs.
They disagreed on one study ID, one exclusion reason and whether to include
the lake paper. The comparison counts each distinct ID once, before
applying manual duplicate links.

**Resolve the differences.** Edit only the last four columns of
`conflicts.csv` (`action`, `duplicate_of`, `reason`, `study_id`).
Keep every row. Leave all four cells empty for an unresolved conflict.
For the example, use the [completed table](examples/screening/resolutions.csv).

```sh
uv run --no-sync papergraph-screen review.json --reviewers selection.csv reviewer-b.csv --resolutions resolutions.csv > agreed.md
uv run --no-sync papergraph-screen review.json --reviewers selection.csv reviewer-b.csv --resolutions resolutions.csv --format input > agreed.json
```

The [report](examples/screening/comparison.md) shows both opinions on
disputed papers, the resolutions and the updated flow. Save the original
tables and the `--format json` result to keep the full decision history.
`agreed.json` contains only the merged review for reuse with `papergraph-screen`.

In MCP, pass the edited `comparison.conflicts_csv` back as `resolutions`
with the same reviewer inputs. You can also give a map such as
`{"local:lake": {"action": "exclude_full_text", "reason": "No field measurements"}}`.
See `comparison.rows` for the original decisions and `comparison.decisions`
for the merged map.

An exact match requires the same action, reason, study ID and duplicate
target. PaperGraph normalizes paper IDs before comparing them. A missing
decision counts as incomplete. Fill it in on the original reviewer table.
Incomplete and disputed IDs stay pending in the screening flow. Reviewers
can also agree that a paper still needs retrieval or assessment, so the
flow may show pending work even after all conflicts are resolved.

### Extract study data from PDFs

> Use extract_study_data on the included reports. Show sample sizes,
> methods, mean nightly cooling and standard deviations with page numbers.
> Keep the winter follow-up linked to the original study. Leave all rows
> pending until I check the source pages.

Map up to five paper IDs to PDF names from `list_pdfs` or handles from
`open_paper` or `open_zotero_item`. The extraction runs offline.
For a standalone batch, you can use local IDs.

```json
{"pdfs": {"local:north": "north.pdf", "local:followup": "winter.pdf"}}
```

To continue a review, also pass `review` with the original `dataset`,
`criteria` and final `decisions` from the screening step. For two reviewers,
use `comparison.decisions`. Only included IDs can be mapped. The tool skips
reports with a retraction flag in that review. Check the PDF names yourself.
PaperGraph cannot verify that each file belongs to the supplied ID.

Each row links to a PDF page, a character offset and the source passage.
Use `read_pdf` with the row's file, page and offset, or `view_pdf_page`
to inspect the original layout. Several rows can come from one sentence.
Check the groups, units, time points and overlapping populations before
using any values. Reports with the same `study_id` may share observations.

**Try the fictional example.** Start in the project folder with Poppler
and pdfLaTeX installed. The three reports cover two studies.

```sh
mkdir -p dist/extraction
for paper in examples/extraction/*.tex; do
  pdflatex -no-shell-escape -halt-on-error -output-directory=dist/extraction "$paper"
done
export PAPERGRAPH_PDF_DIR="$PWD/dist/extraction"
uv run --no-sync papergraph-extract examples/extraction/pdfs.json --review examples/screening/review.json --format csv > candidates.csv
```

Edit only the last five columns. Set `decision` to `accept`, `reject` or
`pending`. Add `outcome`, `group`, `timepoint` and `note` as needed.
Keep every row and preserve the source fields as text. In the
[worked example](examples/extraction/checked.csv), the coastal paper
reports 3 sites and 36 nights. The reviewer chose nights as the sampling
unit. See the [report with page references](examples/extraction/report.md).

```sh
uv run --no-sync papergraph-extract examples/extraction/pdfs.json --review examples/screening/review.json --checked candidates.csv --format accepted > accepted.csv
```

Use the same PDF files, order and filters when importing decisions. The
tool checks the evidence columns against a fresh extraction. If your PDF
reader produces different text or offsets, review the new table. In MCP,
pass the entire edited table as `checked_csv` and save `accepted_csv`.
The default Markdown report and `--format json` retain all decisions.

**Coverage.** English text patterns identify possible counts, methods,
results and labelled values such as `mean = 3.2 K`, `SD = 0.8 K`, ratios,
confidence intervals and p-value thresholds. Optional `outcomes` (up to
eight phrases, or repeat `--outcome`) narrow results and statistics to
sentences containing a phrase. A mention does not establish which value
belongs to which outcome. Read adjacent sentences too.

Per PDF, the tool shows up to 5 method passages, 6 sample sizes, 6 results
and 20 statistics in reading order. It skips blocks over 600 characters
and flags truncation. Check tables, scans, complex formulas and unlabelled
values manually. Use the [meta-analysis tool](#run-a-meta-analysis) after checking the data.

### Run a meta-analysis

> Use meta_analysis with the settings and six fictional studies from
> examples/meta/analysis.json. Compare cloudy nights with clear nights.
> Show each study's weight, the pooled difference and the forest plot.

The [example](examples/meta/analysis.json) compares two independent groups
in each study. The difference is **cloudy minus clear**. A negative value
means less cooling on cloudy nights. The [report](examples/meta/report.md)
gives a pooled difference of −0.489 K with a 95% interval from −0.780
to −0.197 K. All six datasets are fictional.

![Forest plot for six fictional studies](examples/meta/forest.svg)

```sh
uv run --no-sync papergraph-meta examples/meta/analysis.json
uv run --no-sync papergraph-meta examples/meta/analysis.json --format svg > forest.svg
uv run --no-sync papergraph-meta examples/meta/analysis.json --format csv > estimates.csv
```

In MCP, pass the JSON object as `analysis`. Choose `model` explicitly
(`fixed` or `random`). Use 2 to 100 independent studies with distinct
`study_id` values, one outcome, one time point and one common scale.
Choose a measure before looking at the results.

| Measure | Fields for each study | Calculation |
| --- | --- | --- |
| `mean` | `n`, `mean`, `sd` | Study mean with variance SD²/n |
| `mean_difference` | `first` and `second`, each with `n`, `mean`, `sd` | First mean minus second mean. The variances of independent means add. |
| `estimate` | `estimate`, `se` | Precomputed additive estimate with variance SE² |

For differences, include two names in `groups` in subtraction order.
Use the independent-group formula only for independent samples. For
paired or clustered observations, obtain an estimate and standard error
that account for dependence before using `estimate`. Do not enter raw
odds ratios or risk ratios on this additive scale.

**Use reviewed CSV data.** Omit `studies` and pass the extraction tool's
`accepted_csv` alongside `analysis`. In the terminal, save settings such
as these in `plan.json` and run
`uv run --no-sync papergraph-meta plan.json --accepted accepted.csv`.

```json
{
  "outcome": "Nightly cooling",
  "unit": "K",
  "timepoint": "Summer",
  "measure": "mean_difference",
  "groups": ["Cloudy", "Clear"],
  "model": "random"
}
```

Each group needs one accepted sample size, mean and SD from the same
report. Label all three with the outcome, time point, study ID and group.
For a single mean use one group name or leave the group blank throughout.
Both mean and SD must carry the specified unit. The importer uses exact
outcome and time point labels and skips other statistics. It checks the
CSV without reopening PDFs. Use `--format json` to trace the input rows
and pages. Keep the original extraction for verification.

The earlier [extraction example](examples/extraction/report.md) contains
two seasons from North Ridge and an undated coastal sample. It cannot
supply the independent two-group comparisons in this plan. PaperGraph
rejects duplicate studies and mixed follow-ups. Check for shared samples
across different IDs yourself.

**Methods and limits.** Fixed-effect weights are 1/v, where v is the
sampling variance. Random-effects weights are 1/(v + τ²). The
[Paule–Mandel estimator](https://www.statsmodels.org/stable/_modules/statsmodels/stats/meta_analysis.html)
sets τ² to zero when Q ≤ k − 1 and otherwise solves for a weighted residual
sum of squares of k − 1. Both models report Cochran's Q with a chi-square
tail probability, the conventional Q-based I² and the Paule–Mandel τ².
Only the random-effects model uses τ² in its weights.

All intervals use the normal approximation. They can be too narrow with
few studies. Check whether pooling is meaningful before interpreting a
summary. See the Cochrane Handbook on
[effect measures](https://www.cochrane.org/authors/handbooks-and-manuals/handbook/current/chapter-06)
and [meta-analysis](https://www.cochrane.org/authors/handbooks-and-manuals/handbook/current/chapter-10).

### Check sensitivity and funnel asymmetry

> Run meta_diagnostics on the same analysis and accepted CSV. Show which
> omission changes the estimate most, whether the sign changes and how
> heterogeneity changes. Plot the funnel and explain whether the Egger
> test applies. Keep all studies in the main analysis.

Use the same `analysis` object and optional `accepted_csv` as
`meta_analysis`. In the terminal, add `--diagnostics` to `papergraph-meta`.
These examples use fictional data.

```sh
uv run --no-sync papergraph-meta examples/meta/analysis.json --diagnostics
uv run --no-sync papergraph-meta examples/meta/analysis.json --diagnostics --format csv > omissions.csv
uv run --no-sync papergraph-meta examples/meta/twelve.json --diagnostics --format svg > funnel.svg
uv run --no-sync papergraph-meta examples/meta/twelve.json --diagnostics --format json > diagnostics.json
```

**Leave one study out.** Each row gives the estimate after omitting the
named study. PaperGraph recalculates weights, 95% intervals, I² and τ²
using the original model. The change column subtracts the full estimate
from the new one. With only two studies, the tool skips these refits.

In the [six-study example](examples/meta/sensitivity.md), the estimate
changes most when Fir Lake is omitted. All six estimates stay negative.
Inspect the study's design and data before drawing conclusions about
its influence. The tool never changes the original selection.

**Funnel plot.** The [second example](examples/meta/twelve.json) has
12 independent estimates. More precise studies appear at the top.
The dashed limits show the fixed-effect center ± 1.96 times each standard
error, even when the main analysis uses random effects. The limits assume
a common effect. The JSON result includes the point data in `studies`.

![Funnel plot of 12 fictional estimates](examples/meta/funnel.svg)

**Egger's regression.** PaperGraph regresses the estimate divided by its
standard error on inverse standard error. The two-sided t test of the
intercept uses k − 2 degrees of freedom. See the
[classical regression test in metafor](https://wviechtb.github.io/metafor/reference/regtest.html).
The tool skips the test with fewer than 10 studies, similar standard
errors or negligible residual variation. PaperGraph uses a maximum to
minimum SE ratio below 1.10 as a practical check for similar precision.
This cutoff is a software choice. Check the spread visually too.

In the [12-study report](examples/meta/diagnostics.md), the two-sided
p-value is about 0.015. The estimates vary with precision. Possible
explanations include differences in study design, genuine heterogeneity,
chance and selective reporting. Some effect measures are correlated with
their own standard errors. Inspect protocols, registrations and missing
outcomes before judging publication bias. A symmetric plot or a large
p-value cannot rule it out. See the
[Cochrane Handbook on missing evidence](https://www.cochrane.org/authors/handbooks-and-manuals/handbook/current/chapter-13).

### Draft a review article in LaTeX

> Use draft_review_article with my completed review, analysis and BibTeX.
> Keep my objective and discussion. Show which report supplied each
> estimate and list the details I still need to verify.

The [example article](examples/article/main.tex) uses six fictional
studies. Run this command from the repository to reproduce it in a new
directory.

```sh
uv run --no-sync papergraph-article examples/article/article.json \
  examples/article/review.json examples/meta/analysis.json \
  --bibtex examples/article/sources.bib --output my-article --pdf
```

Omit `--pdf` to generate sources without installing TeX. The command
writes `main.tex`, [references.bib](examples/article/references.bib) and
`manifest.json`. The manifest records screening counts, study-to-report
links, citation keys, numerical results and warnings. Choose a new folder
on each run to preserve edits. The MCP tool returns the same information
and both source files as text. Only the CLI can run TeX.

| Input | What to supply |
| --- | --- |
| [article](examples/article/article.json) | Give a title and objective. Optionally include an array of authors, background, discussion and a `report_ids` mapping. Use plain text. Set `fictional` to true for demonstrations. |
| [review](examples/article/review.json) | Include the dataset, criteria and final decisions. Resolve pending records and any retraction flags on included reports first. |
| [analysis](examples/meta/analysis.json) | Use the same inputs as `meta_analysis`. Each study ID must match an included study in the review. |
| `accepted_csv` or `--accepted` | To use accepted extraction rows, omit `studies` from the analysis. Citations in the study table include the source PDF pages. |
| `bibtex` or `--bibtex` | Optional [source metadata](examples/article/sources.bib). PaperGraph matches entries by record ID or bibliography key and rebuilds references from literal fields. Check author names, titles, years and formatting. |

If several reports describe one study, supply the retained report ID in
`article.report_ids`, for example `{"Fir Lake": "local:FirLake"}`. A CSV
already identifies the report. Any explicit choice must agree with it.
The draft cites additional eligible reports separately. Explain why they
did not supply a separate estimate.

PaperGraph recalculates the model and diagnostics and writes an English
draft with the recorded methods, study inputs, weights, results and
limitations. The selection diagram, forest plot and funnel plot use
editable TikZ in the same file. The optional PDF build runs pdfLaTeX,
BibTeX and two more pdfLaTeX passes. Install a TeX distribution with
TikZ, booktabs, longtable, caption, fancyhdr, titlesec and hyperref.
For text outside pdfLaTeX's character set, compile the sources separately
with a Unicode engine and fonts that cover the text.

The example lacks a dated search log. The draft flags this gap.
Verify the search strategy, study independence, risk of bias, source
values and conclusions before submission. Add protocol details, funding
and disclosures as applicable. A selection diagram alone cannot establish
complete PRISMA reporting.

### Review an edited article

> Check my edited article against the screening decisions and original
> analysis. Show the lines where the numbers disagree, flag conclusions
> that need closer reading and map the draft to PRISMA 2020.

Run the offline review on the [fictional draft](examples/article/main.tex)
to reproduce the [review report](examples/article/peer-review.md).

```sh
uv run --no-sync papergraph-peer-review examples/article/main.tex \
  examples/article/review.json examples/meta/analysis.json \
  --article examples/article/article.json \
  --references examples/article/references.bib
```

The MCP tool accepts `latex` and optional `references` as the **current**
manuscript and bibliography text. Supply the original `review` and
`analysis` objects. Include `article` for report choices and fictional
data labels. For extracted data, use the same `accepted_csv` or
`--accepted` file as for drafting. The tool never runs TeX, opens
included files or sends manuscript content to online libraries.

PaperGraph reruns the original model from the inputs. It checks the
reported counts, pooled estimate, interval, heterogeneity and available
diagnostics. It compares numbers at their printed precision and checks
the order of groups, study links and citations. Source changes to the
generated tables and TikZ plots need inspection because a formatting
change can also trigger a difference.

| Finding | How to use it |
| --- | --- |
| `fix` | Resolve a conflict with the supplied inputs, an unfinished selection decision or a broken citation. |
| `review` | Inspect the highlighted passage or source. Language about causation, equivalence, significance or publication bias can require context. |
| `unchecked` | Check an unrecognized statement, missing input or external file by hand. |

Use `--format json` to obtain individual observed and expected values,
source line numbers and the refit. With `--fail-on-fix`, the CLI prints
the report and exits with status 2 when fixes remain.

The [PRISMA 2020 checklist](https://www.prisma-statement.org/prisma-2020-checklist)
map uses English text patterns to suggest a location for each item and
sub-item. Review all 42 rows, including applicability and the separate
abstract checklist. An empty location can mean that wording changed.
The checks target single-file English PaperGraph drafts. They cannot
establish reporting compliance, validate the original measurements or
replace an independent methodological review. For source-level evidence,
also [check the claims in the draft](#check-the-claims-in-a-draft).

### Revise a reviewed article

> Recalculate the results and correct the reported numbers in my
> PaperGraph draft. Preserve my discussion. Show every edit and list
> the findings that still need a decision.

Use the same inputs as `peer_review_article`. The tool reviews the
current source again, so an earlier report or line number cannot apply a
stale change. The CLI writes to a **new directory**. Try this with the
[fictional manuscript containing deliberate errors](examples/article/with-errors.tex).

```sh
uv run --no-sync papergraph-peer-review examples/article/with-errors.tex \
  examples/article/review.json examples/meta/analysis.json \
  --article examples/article/article.json \
  --references examples/article/references.bib --revise revision-1
```

The default run corrects four fields in this example. It restores the
record count, the order of the two groups, the sign of the pooled estimate
and one study weight. It preserves the discussion. For the
[six-edit example](examples/article/changes.md), use a fresh directory
and add `--qualify-claims` or set `qualify_claims` to true in MCP.
This opt-in mode can also qualify a few exact English discussion sentences
about causation, equivalence, significance when the interval includes zero
and publication bias when the analysis skipped Egger's test. Read each
replacement in context.

| File | Contents |
| --- | --- |
| `original.tex`, `main.tex` | Original and revised source. The input file stays intact. |
| `references.bib` | Unmodified bibliography when supplied. |
| `changes.md`, `changes.patch` | Before and after text with original line and column numbers, plus a unified diff. |
| `before.md`, `after.md` | Independent runs of the same checks on both versions. |
| `revision.json` | Status, changes, both structured reports and any reasons for withholding edits. |

MCP returns both sources and the patch under `files`, with `changes`,
`markdown`, `before` and `after` in the result. No TeX is executed.
With `--revise`, `--fail-on-fix` checks the **repeat** review.

Automatic edits target recognizable PaperGraph paragraphs and study rows.
Keep the generated section headings and paragraph line breaks when possible.
Conflicts involving study links, pending selection, retractions, report
identifiers, duplicate citation keys or measurement units block revision.
Check `after.md` even if the status is `unchanged`. Custom prose, figures,
unrecognized values, bibliographic corrections and missing search details
can still need manual work. No missing PRISMA information is invented.

### Prepare a journal package

> Prepare a local working copy for PLOS ONE using my revised manuscript
> and author details. Keep the figures separate. Show what I need to
> verify before submission.

The [sample manuscript](examples/journal/revised.tex), author details
and study data are fictional. This command creates a new working directory
and a ZIP. PaperGraph never submits files or contacts an editor.

```sh
uv run --no-sync papergraph-submit examples/journal/revised.tex \
  examples/article/references.bib examples/article/article.json \
  examples/article/review.json examples/meta/analysis.json \
  examples/journal/submission.json --output journal-copy --pdf
```

Omit `--pdf` for a source-only package. Use `--pdf` only with trusted
LaTeX and BibTeX. It runs pdfLaTeX with shell escapes disabled, BibTeX
and Poppler locally. Install the packages used by `papergraph-article`
and the journal template, including lineno, setspace, changepage, cite,
lastpage, microtype, parskip and standalone. Use `--accepted` for the
same extraction CSV used to fit the model.

For MCP, pass the current `latex` and `references` text, the original
`article`, `review` and `analysis` objects, optional `accepted_csv` and
the [submission details](examples/journal/submission.json). The tool
returns text files, counts and author tasks without executing TeX.
Keep the generated preamble, title, byline and figure wrappers. Body
edits are carried into the formatted copy. Resolve external includes
first. If the article already lists authors, match their order and
spelling. Supply contributions, disclosures and prior correspondence
in your own words.

**Choosing a journal.** Set `journal` to `"plos_one"` for the built-in
profile. It adds a study-design subtitle if needed, builds a title page,
applies line numbering and double spacing, and separates figures from
captions. It checks title lengths, estimated abstract length, abstract
citations, footnotes and required author details. PDF builds also check
the letter length. Verify the latest [PLOS ONE guidelines](https://journals.plos.org/plosone/s/submission-guidelines),
[LaTeX instructions](https://journals.plos.org/plosone/s/latex) and
[figure specifications](https://journals.plos.org/plosone/s/figures).
The bundled `plos2025.bst` comes unchanged from the PLOS LaTeX template
and retains its LaTeX Project Public License notice.

For another journal, replace the `journal` value with a profile using
the editor's instructions. This example uses illustrative limits.

```json
{
  "name": "Example Journal",
  "title_characters": 180,
  "short_title_characters": 60,
  "abstract_words": 250,
  "abstract_citations": false,
  "line_numbers": true,
  "double_spacing": true,
  "separate_figures": false,
  "bibliography": "unsrt"
}
```

Custom profiles support `unsrt`, `plain` and `abbrv`. Omit a numeric
limit to skip it. A custom profile cannot reproduce a publisher's own
document class. Review the formatted output against the journal template.

| Files | Purpose |
| --- | --- |
| `main.tex`, `references.bib`, optional `main.pdf` | Journal copy with title page, author affiliations and correspondence address. |
| `cover-letter.tex`, [cover-letter.txt](examples/journal/cover-letter.txt), optional `cover-letter.pdf` | Editable letter using supplied author statements. |
| `Fig1.tex`, `Fig2.tex`, … | Separate figure sources when requested. With `--pdf`, each also has a 600 dpi LZW-compressed TIFF. |
| `checks/` | [Checklist](examples/journal/checklist.md), source review, portal notes, draft PRISMA worksheet and CLI manifest. Keep these working files private. |

The CLI writes `working-package.zip` for the authors. Select the files
requested by the journal individually. Verify the PRISMA candidate lines,
fill in confirmed PDF pages and prepare the journal's required supporting
documents. The status `blocked` marks known problems, including fictional
data. Use `--fail-on-blocker` to exit with status 2 after writing such a
package. The status `author_review` still requires a human decision.

### Prepare a literature review

> Use PaperGraph to review three papers about asteroid rotation. Group them
> by the methods they use. Check the data and limits. Show the page for
> each finding and give me notes for LaTeX.

Install [Poppler](https://poppler.freedesktop.org/) to read PDF text.
Use `literature_review` with **one** of these inputs.

| Input | What it does |
| --- | --- |
| `query` | Send a topic to online libraries. Try the first three records. Set `limit` to 1–5 to change this. |
| `paper_ids` | Give up to five IDs. You can mix public IDs with [Zotero](#use-your-zotero-library) IDs like `zotero:ABCD2345`. |
| `pdfs` | Map your BibTeX keys to [local PDF names](#read-and-compare-local-pdfs) or open files from this session. This option works offline. |

For public search, `sources` defaults to arXiv, OpenAlex and Crossref.
PaperGraph tries to open a PDF for each record. It skips papers marked
as retracted and reports missing files. A record can lead to a preprint.
Check `version` before you cite it. The number of readable papers can be
smaller than the number you asked for.

For a local review, try these arguments.

```json
{
  "pdfs": {"North": "north.pdf", "South": "south.pdf"},
  "themes": {"Rotation": "rotation period", "Planets": "second planet"},
  "mode": "keyword"
}
```

PaperGraph looks for methods, data, results and limits. Add up to four
`themes` with your own search words. These words stay on your computer.
The tool keeps one matching passage per topic and paper. It can use a
section heading to find a passage. `shared_phrases` shows short phrases
that occur in two or more papers.

- Read `markdown` for a first comparison. Check `counts` and `errors` to
  see which records or libraries were missing.
- Look at `differences` for up to ten pairs of sentences with similar
  wording and different numbers or negation. Check the samples, units and
  conditions. The tool can miss differences when the wording changes.
- In `papers`, use `file` with the `page` and `offset` from `evidence` to
  check the passage with `read_pdf`. The review covers selected passages
  only. It cannot show that the papers agree or disagree.
- Paste `latex` into your draft. It contains short quotes and page citations
  for papers with usable keys. For public and Zotero IDs, check `bibtex`
  before adding the entries. For `pdfs`, use your existing `.bib` file.
  The tool does not change your files.

**Try the example.** The [two sample studies](examples/review) are fictional.
Build `north.tex` and `south.tex` with LaTeX and put both PDFs in your
PDF folder. Run the example above without `themes` to get these
[review notes](examples/review/review.md). The surveys counted 17 and
23 stars in different fields. The numbers alone do not show a conflict.

### Watch for new papers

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
[`build_bibliography`](#cite-several-papers-at-once) or up to five to
[`literature_review`](#prepare-a-literature-review).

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

### Compare versions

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
[PDF folder](#include-local-pdfs). Use `compare_pdf_versions` with
names from `list_pdfs` or files you already opened in this session.

```json
{"previous_file": "v1.pdf", "file": "v3.pdf"}
```

See the [sample report](examples/versions/changes.md). The period
changes from 4.2 to 4.8 hours. The authors also change an equation
and add “do not” to their conclusion. The data are fictional. To try
it, build [v1.tex](examples/versions/v1.tex) and
[v3.tex](examples/versions/v3.tex) with `pdflatex`.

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

### Find an author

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

### Map citations

> Map the first two papers from my list. Which sources do both papers cite?
> Show me recent papers that cite them. Make a diagram and give me the
> titles and links for the shared sources.

This example uses made-up papers. The two dark blue papers both cite the
green paper on star rotation. Each arrow points to the paper being cited.

![Two papers share a source on star rotation. Two newer papers cite them.](examples/citation-map.svg)

Pass one to five IDs in `paper_ids` to `map_papers`. You can use the
`openalex` field from `author_papers` or `search_papers`. The default
`limit` adds up to five references and up to five recent papers that cite
your papers. Set it to a number from 1 to 10. Shared references come first.

- `nodes` gives each paper's ID, title and link. `seed` marks your input
  papers. `edges` lists the links from each paper to the papers it cites.
- `shared_references` lists the IDs of sources on the map that at least
  two input papers cite. Use them with [`build_bibliography`](#cite-several-papers-at-once).
- Put `mermaid` in a Mermaid code block on GitHub. For an SVG, save `dot`
  as `map.dot` and run `dot -Tsvg map.dot -o map.svg` with [Graphviz](https://graphviz.org/).
- Check `warnings` for missing data. The map shows a sample of
  [OpenAlex links](https://help.openalex.org/data/works/citations/).
  OpenAlex can group an arXiv preprint and a journal article in one record.
  Read the text before you say that one paper supports another.

### Open a paper and cite a page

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

### Cite several papers at once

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
   See the [LaTeX example](examples/main.tex).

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

### Find missing citations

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

For a local test, use the [sample source](examples/audit/source.tex) from the
[offline example](#run-a-full-check-in-the-terminal). Put `source.pdf` in
your shared PDF folder. Here is a complete call to `suggest_citations` for
one sentence from [the draft](examples/audit/uncited.tex).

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

### Check a LaTeX project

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
If you already connected the server, [change the setup](#check-or-change-your-setup) first.

```sh
uv run setup_mcp.py codex --tex-dir "/path/to/thesis"
uv run setup_mcp.py claude --tex-dir "/path/to/thesis"
uv run setup_mcp.py desktop --tex-dir "/path/to/thesis"
```

This sets `PAPERGRAPH_TEX_DIR`. Your app can now call `check_project`
with just `{"main_file": "main.tex"}`. It can ask the server to read
other TeX and BibTeX files under this folder too. Choose only a folder
you want to share. Access is off by default. Use `--pdf-dir` separately
for [source PDFs](#include-local-pdfs).

**Read the results.** The [sample report](examples/project/report.md)
shows a difference between 18 stars in [a chapter](examples/project/chapters/count.tex)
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

### Check a draft before submission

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

The default is **offline**. Put PDFs in your [PDF folder](#include-local-pdfs)
or use files from the current session. The app can see your draft and the
results. For a local check without an AI app, use the terminal command below.

For an **online** check, ask the app to set `online` to `true`. PaperGraph
sends paper IDs to libraries. It keeps the draft text out of library requests.
It checks the title and year at the first use of each key and tries to find
an open PDF for claims with no local copy. A journal DOI takes priority over
a preprint. For an arXiv ID, the tool checks for a newer version. If it finds
one, pass the two IDs in `compare_versions` to [compare versions](#compare-versions).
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

To try the [sample report](examples/submission/report.md), use pdfLaTeX
and Poppler. The [draft](examples/submission/draft.tex) and the
[source](examples/audit/source.tex) use fictional data.

```sh
mkdir -p dist
pdflatex -no-shell-escape -output-directory=dist examples/audit/source.tex
uv run --no-sync papergraph-check examples/submission/draft.tex examples/submission/references.bib --pdf-dir dist --pdf Survey=source.pdf --mode keyword
```

### Check the claims in a draft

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

#### Run a full check in the terminal

After basic setup, run this from the project folder. It checks all rows
and prints one JSON report. The report can contain private draft text.

```sh
uv run --no-sync papergraph-audit main.tex references.bib > report.json
```

Try the [offline example](examples/audit) with Poppler and pdfLaTeX.

```sh
mkdir -p dist
pdflatex -no-shell-escape -output-directory=dist examples/audit/source.tex
uv run --no-sync papergraph-audit examples/audit/draft.tex examples/audit/references.bib --offline --pdf-dir dist --pdf Survey=source.pdf
```

The example has one text match and two possible conflicts on PDF page 2.
The draft changes 17 to 18 and drops the word “not”. You can repeat `--pdf`
for other keys. Choose `--mode keyword` for a search by words only.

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
Online search sends your query to the libraries you select. Author search
sends names, ORCID iDs or author IDs to OpenAlex. Paper lookups send paper IDs.
Opening papers, comparing arXiv versions, checking earlier work, checking claims, suggesting citations and
running `--check-pdf` can download PDFs. Only [saved watches](#watch-for-new-papers)
keep a local search history. The key check runs locally.
Your AI app may keep a copy of the chat.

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

[PaperGraph](../README.md) · [Setup](setup.md) · [Search](search.md) · [LaTeX](latex.md) · **Reviews** · [Manuscripts](manuscripts.md) · [Tools](tools.md)

# Literature reviews and meta-analysis

- [Compare an idea with earlier work](#compare-an-idea-with-earlier-work)
- [Prepare a literature review](#prepare-a-literature-review)
- [Screen papers for a systematic review](#screen-papers-for-a-systematic-review)
- [Combine searches and trace each record](#combine-searches-and-trace-each-record)
- [Compare two independent reviews](#compare-two-independent-reviews)
- [Extract study data from PDFs](#extract-study-data-from-pdfs)
- [Assess risk of bias](#assess-risk-of-bias)
- [Compare risk-of-bias assessments](#compare-risk-of-bias-assessments)
- [Run a meta-analysis](#run-a-meta-analysis)
- [Check sensitivity and funnel asymmetry](#check-sensitivity-and-funnel-asymmetry)
- [Check sensitivity to risk of bias](#check-sensitivity-to-risk-of-bias)
- [Compare risk-of-bias scenarios](#compare-risk-of-bias-scenarios)

Run terminal examples from the [local project folder](setup.md#quick-start) unless a step says otherwise.

## Compare an idea with earlier work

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
  [Zotero](setup.md#use-your-zotero-library) IDs such as `zotero:ABCD1234`.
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
[Search by meaning](setup.md#search-pdfs-by-meaning) can also find a related passage.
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
nights. They used different sites. See the [report](../examples/novelty/report.md)
and [LaTeX notes](../examples/novelty/notes.tex). With pdfLaTeX and Poppler,
make the two PDFs in your [PDF folder](setup.md#include-local-pdfs). If you use
`dist` as the folder, run these commands in the PaperGraph folder.

```sh
mkdir -p dist
pdflatex -no-shell-escape -output-directory=dist examples/novelty/coast.tex
pdflatex -no-shell-escape -output-directory=dist examples/novelty/hill.tex
```

Pass the [sample input](../examples/novelty/request.json) to `check_novelty`.
To build the notes in Overleaf, upload `main.tex`, `notes.tex` and
`references.bib` from the [example folder](../examples/novelty).

## Prepare a literature review

> Use PaperGraph to review three papers about asteroid rotation. Group them
> by the methods they use. Check the data and limits. Show the page for
> each finding and give me notes for LaTeX.

Install [Poppler](https://poppler.freedesktop.org/) to read PDF text.
Use `literature_review` with **one** of these inputs.

| Input | What it does |
| --- | --- |
| `query` | Send a topic to online libraries. Try the first three records. Set `limit` to 1–5 to change this. |
| `paper_ids` | Give up to five IDs. You can mix public IDs with [Zotero](setup.md#use-your-zotero-library) IDs like `zotero:ABCD2345`. |
| `pdfs` | Map your BibTeX keys to [local PDF names](search.md#read-and-compare-local-pdfs) or open files from this session. This option works offline. |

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

**Try the example.** The [two sample studies](../examples/review) are fictional.
Build `north.tex` and `south.tex` with LaTeX and put both PDFs in your
PDF folder. Run the example above without `themes` to get these
[review notes](../examples/review/review.md). The surveys counted 17 and
23 stars in different fields. The numbers alone do not show a conflict.

## Screen papers for a systematic review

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
This is a small batch. If you ran several searches, [combine the saved results](#combine-searches-and-trace-each-record)
before making decisions.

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
keep both reports. The [example](../examples/screening/review.json) has nine
records, two duplicates and three included reports from two studies.
See the [selection table](../examples/screening/selection.csv) and
[report with the flow diagram](../examples/screening/report.md).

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

## Combine searches and trace each record

> Combine my two saved searches with combine_review_searches. Show me where
> each duplicate came from, which searches failed and which hit their limits.
> Leave the screening decisions pending.

Pass the complete outputs of `search_review_records` in the `batches` array.
Use 2–20 individual searches with at most 200 raw records in total.
Save the result as `dataset` for `systematic_review`. Combining and screening
work offline. A single saved search also works directly.

Try the [first search](../examples/search/clouds.json) and
[second search](../examples/search/cooling.json) with fictional records.

```sh
uv run --no-sync papergraph-screen examples/search/clouds.json --combine examples/search/cooling.json --format input > combined.json
uv run --no-sync papergraph-screen combined.json --format search-log > search-log.csv
uv run --no-sync papergraph-screen combined.json --format csv > selection.csv
uv run --no-sync papergraph-screen combined.json --format search-plan > search-plan.json
```

The [search log](../examples/search/search-log.csv) maps each query and library
to the original `row` numbers in the [selection table](../examples/search/selection.csv).
Rows 1 and 3 have the same DOI. The [report](../examples/search/report.md)
counts four records, one duplicate and three pending decisions. Records without
a public ID get a local ID specific to the batch, source and rank. Keep the batch
order fixed once screening begins.

| Status | How to read the record count |
| --- | --- |
| `ok` | The library returned the recorded number of items. Zero means an empty result. |
| `at_limit` | The batch filled its limit. More results may exist. |
| `failed` | The count is unknown. Check the saved error before retrying. |

The MCP screening result includes `search_log` and `search_csv`. Both preserve
the batch start time, public search parameters and ordered IDs. For example,
arXiv receives `all:"nightly" AND all:"cooling"` for the query `nightly cooling`.
Authentication headers and the Crossref contact address are omitted. Use only
public terms. The query itself will appear in the log and manuscript.

To repeat the search, pass each object in [search_plan](../examples/search/search-plan.json)
to `search_review_records`. This step contacts the libraries again. Save fresh
results separately because rankings and records can change. A capped search
cannot establish complete coverage. Older summaries still work for screening,
but without saved request details PaperGraph cannot export a per-source log
or combine them.

## Compare two independent reviews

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

In the terminal, try the [example folder](../examples/screening).
The existing `selection.csv` is reviewer A's table. The second reviewer
used [reviewer-b.csv](../examples/screening/reviewer-b.csv).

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
For the example, use the [completed table](../examples/screening/resolutions.csv).

```sh
uv run --no-sync papergraph-screen review.json --reviewers selection.csv reviewer-b.csv --resolutions resolutions.csv > agreed.md
uv run --no-sync papergraph-screen review.json --reviewers selection.csv reviewer-b.csv --resolutions resolutions.csv --format input > agreed.json
```

The [report](../examples/screening/comparison.md) shows both opinions on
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

## Extract study data from PDFs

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
[worked example](../examples/extraction/checked.csv), the coastal paper
reports 3 sites and 36 nights. The reviewer chose nights as the sampling
unit. See the [report with page references](../examples/extraction/report.md).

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

## Assess risk of bias

> Prepare a risk-of-bias worksheet for the included studies. Group reports
> from the same study. Show the PDF passages for each question and leave
> ratings pending until I supply my judgments.

Use `assess_risk_of_bias` with a [screening review](../examples/screening/review.json),
a [map of up to five PDFs](../examples/extraction/pdfs.json) and a `plan`.
Start with an outcome and an optional time point. Use a separate plan for
each result you want to assess.

```json
{"outcome": "Nightly cooling", "timepoint": "Summer"}
```

The default questions cover selection, confounding, measurement, missing
data and reporting. Replace them with questions and search terms suited to
your study design, as in the [example plan](../examples/bias/plan.json).
This is a general worksheet. For randomized trials, follow your chosen
assessment method, such as [Cochrane RoB 2](https://www.cochrane.org/authors/handbooks-and-manuals/handbook/current/chapter-08).
PaperGraph does not implement its decision algorithms.

**Inspect the suggestions.** The tool looks for domain terms in each PDF.
It shows up to two matching sentences per report and domain, skipping
passages longer than 600 characters. Check that the text concerns the right
outcome, comparison and time point. Read the surrounding pages. An empty
search does not establish that a method was absent. Verify the PDF mapping
and check warnings about omitted, unreadable or retracted reports.

**Record your judgment.** Add a `reviewer` label and a `judgments` array
to the plan. For each study and domain, provide a reason, a rating
(`low`, `some_concerns`, `high` or `unclear`) and one to five passages.
Leave the entry out to keep it pending. See the [fictional judgments](../examples/bias/reviewed.json).

Copy a candidate from the JSON result or supply your own `paper_id`, PDF
`page` and `quote`. Page numbers start at 1. The tool checks the quote against
that page, allowing whitespace differences. If the text occurs more than
once, give its zero-based character `offset` from `read_pdf`. A mismatched
quotation stops the export. Check the interpretation yourself.

**Try the example offline.** Build the three [example PDFs](#extract-study-data-from-pdfs)
and set `PAPERGRAPH_PDF_DIR` as shown above. The two North Ridge reports
contribute evidence to one study. Four judgments have evidence and two
questions remain open.

```sh
uv run --no-sync papergraph-bias examples/screening/review.json examples/extraction/pdfs.json examples/bias/plan.json --format json > candidates.json
uv run --no-sync papergraph-bias examples/screening/review.json examples/extraction/pdfs.json examples/bias/reviewed.json --format svg > ratings.svg
```

![Fictional reviewer judgments for two studies. Missing data remains pending in both studies.](../examples/bias/ratings.svg)

The [Markdown report](../examples/bias/report.md) groups reasons and page
references by study. The [CSV](../examples/bias/ratings.csv) has one row
per cited passage and one per pending judgment. Count judgments by study
and domain. Ratings do not change screening decisions or study weights.
You can [include the judgments and page citations in a review article](manuscripts.md#include-risk-of-bias-judgments).

## Compare risk-of-bias assessments

> Compare our independent assessments. Show me where the ratings agree
> but the reasons or passages differ. Keep those questions open until we
> send you our joint decisions.

Give each reviewer a copy of the same [blank plan](../examples/bias/plan.json).
Use distinct reviewer labels and keep the outcome, time point, questions and
search terms the same. Collect the two assessments separately. PaperGraph
cannot verify who filled them in.

Call `reconcile_risk_of_bias` with the screening `review`, the shared `pdfs`
map and the two completed plans as `reviewer_a` and `reviewer_b`. It checks
each quotation against the PDF, including passages cited by only one reviewer.
Each study and domain contributes one row, even when a study has several reports.

| Status | What goes into the joint plan |
| --- | --- |
| `agreed` | Both reviewers gave the same rating, reason and set of verified passages. The judgment carries over. |
| `conflict` | At least one field differs. The judgment stays pending. |
| `incomplete` | One or both reviewers left the judgment blank. Complete the original plans first. |
| `resolved` | The joint plan uses the reviewers' explicit resolution. The comparison retains both original judgments. |

To settle a conflict, use a third copy of the blank plan. Identify the
person or panel in `reviewer` and add only the disputed judgments you have
settled, each with a rating, reason and PDF evidence. Pass this plan as
`resolutions` alongside the two original plans. Keep the full JSON result
for the decision history. Reuse its `plan` with `assess_risk_of_bias` or as
`bias_input.plan` in the [article workflow](manuscripts.md#include-risk-of-bias-judgments).

**Try the fictional example.** Use the [same three PDFs](#extract-study-data-from-pdfs)
and `PAPERGRAPH_PDF_DIR` as above. Compare [reviewer A](../examples/bias/reviewed.json)
and [reviewer B](../examples/bias/reviewer-b.json), then apply the
[panel's decision](../examples/bias/resolutions.json).

```sh
cd examples/bias
uv run --no-sync papergraph-bias ../screening/review.json ../extraction/pdfs.json reviewed.json --compare reviewer-b.json --format csv > comparison.csv
uv run --no-sync papergraph-bias ../screening/review.json ../extraction/pdfs.json reviewed.json --compare reviewer-b.json --resolutions resolutions.json --format plan > joint.json
```

In the [comparison report](../examples/bias/comparison.md), the panel settled
the North Ridge selection question. Both reviewers rated selection at Coast
as `unclear`, but their reasons differ. The joint plan leaves that question
open. Use `--format json` for both sets of verified passages or `--format svg`
for the joint ratings. In the CSV, `@` marks the character offset on the PDF page.
Use the joint plan to [check how the ratings affect a pooled estimate](#check-sensitivity-to-risk-of-bias).

## Run a meta-analysis

> Use meta_analysis with the settings and six fictional studies from
> examples/meta/analysis.json. Compare cloudy nights with clear nights.
> Show each study's weight, the pooled difference and the forest plot.

The [example](../examples/meta/analysis.json) compares two independent groups
in each study. The difference is **cloudy minus clear**. A negative value
means less cooling on cloudy nights. The [report](../examples/meta/report.md)
gives a pooled difference of −0.489 K with a 95% interval from −0.780
to −0.197 K. All six datasets are fictional.

![Forest plot for six fictional studies](../examples/meta/forest.svg)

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

The earlier [extraction example](../examples/extraction/report.md) contains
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

## Check sensitivity and funnel asymmetry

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

In the [six-study example](../examples/meta/sensitivity.md), the estimate
changes most when Fir Lake is omitted. All six estimates stay negative.
Inspect the study's design and data before drawing conclusions about
its influence. The tool never changes the original selection.

**Funnel plot.** The [second example](../examples/meta/twelve.json) has
12 independent estimates. More precise studies appear at the top.
The dashed limits show the fixed-effect center ± 1.96 times each standard
error, even when the main analysis uses random effects. The limits assume
a common effect. The JSON result includes the point data in `studies`.

![Funnel plot of 12 fictional estimates](../examples/meta/funnel.svg)

**Egger's regression.** PaperGraph regresses the estimate divided by its
standard error on inverse standard error. The two-sided t test of the
intercept uses k − 2 degrees of freedom. See the
[classical regression test in metafor](https://wviechtb.github.io/metafor/reference/regtest.html).
The tool skips the test with fewer than 10 studies, similar standard
errors or negligible residual variation. PaperGraph uses a maximum to
minimum SE ratio below 1.10 as a practical check for similar precision.
This cutoff is a software choice. Check the spread visually too.

In the [12-study report](../examples/meta/diagnostics.md), the two-sided
p-value is about 0.015. The estimates vary with precision. Possible
explanations include differences in study design, genuine heterogeneity,
chance and selective reporting. Some effect measures are correlated with
their own standard errors. Inspect protocols, registrations and missing
outcomes before judging publication bias. A symmetric plot or a large
p-value cannot rule it out. See the
[Cochrane Handbook on missing evidence](https://www.cochrane.org/authors/handbooks-and-manuals/handbook/current/chapter-13).

## Check sensitivity to risk of bias

> Keep all six studies in the main analysis. For a second estimate, omit
> studies rated high for measurement bias. Show both intervals, the change
> in the estimate and the PDF pages behind each rating.

Choose the rule before inspecting the results. In the fictional
[six-study analysis](../examples/meta/analysis.json), the reviewers flagged
two reports that used different instruments for cloudy and clear nights.
The [comparison](../examples/sensitivity/report.md) shows how much these
studies contribute to the pooled difference.

| Analysis | Studies | Cloudy minus clear | 95% CI |
| --- | ---: | ---: | ---: |
| Main | 6 | −0.489 K | −0.780 to −0.197 K |
| Without Cedar Point and East Marsh | 4 | −0.293 K | −0.518 to −0.068 K |

The estimate moves 0.196 K toward zero. The change alone cannot tell us
whether the instruments biased the result. Keep both estimates and explain
the rule. With four studies, the interval may be too narrow.

![Four fictional studies remain in the sensitivity analysis. The pooled difference is −0.293 K.](../examples/sensitivity/refit.svg)

Call `bias_sensitivity` with the original `analysis`, optional `accepted_csv`,
completed screening `review`, `assessments` and an explicit `rule`.
The [example rule](../examples/sensitivity/rule.json) selects one domain.

```json
{"domains": ["Measurement"], "omit_ratings": ["high"]}
```

- Give 1–20 assessment batches. Each has `pdfs` and a reviewed or
  [joint plan](#compare-risk-of-bias-assessments) in `plan`. Map up to five
  included reports per batch. Keep each study's reports together and
  include the report that supplied its estimate. Use the same outcome,
  time point and selected domain definitions across batches.
- For direct estimates with multiple reports per study, add `report_ids`
  to the rule, for example `{"North Ridge": "local:north"}`. With a CSV,
  the selected report and file must match the extraction.
- By default, one matching domain omits the study from the refit.
  To require two, use `{"domains": ["Measurement", "Selection"], "omit_ratings": ["high", "unclear"], "min_domains": 2}`.
  A high rating for measurement and a low rating for selection would keep
  the study. An unclear rating for selection instead would omit it.
  Choose the threshold before inspecting results, from 1 to the number of
  selected domains. The CSV records each rating match in `matches_rule`,
  the study count in `matching_domains` and the decision in `study_action`.
- Ratings are `low`, `some_concerns`, `high` and `unclear`.
  A missing judgment stays pending. If any selected judgment is pending,
  no study matches or fewer than two would remain, the tool returns the
  main analysis with `status` set to `skipped` and explains why in `reason`.
  A quotation that fails verification stops the calculation.

**Run the example locally.** Build six one-page PDFs with pdfLaTeX and
Poppler, then pass the [first](../examples/sensitivity/plan-a.json) and
[second](../examples/sensitivity/plan-b.json) batches together.

```sh
mkdir -p dist/sensitivity/pdfs
pdflatex -no-shell-escape -halt-on-error -output-directory=dist/sensitivity examples/sensitivity/reports.tex
export PAPERGRAPH_PDF_DIR="$PWD/dist/sensitivity/pdfs"
pdfseparate dist/sensitivity/reports.pdf "$PAPERGRAPH_PDF_DIR/report-%d.pdf"
uv run --no-sync papergraph-meta examples/meta/analysis.json \
  --bias-sensitivity examples/article/review.json examples/sensitivity/rule.json \
  --bias examples/sensitivity/pdfs-a.json examples/sensitivity/plan-a.json \
  --bias examples/sensitivity/pdfs-b.json examples/sensitivity/plan-b.json
```

The refit uses the original model and recomputes weights, the 95% interval
and heterogeneity. `change` is the refit estimate minus the main estimate.
Use `--format json` for both fits and verified passages, `--format svg` for
the refit forest plot or `--format csv` for the [audit table](../examples/sensitivity/audit.csv).
Each CSV row covers one study and domain. Study weights repeat across
domains. The screening decisions and primary analysis stay unchanged.

## Compare risk-of-bias scenarios

Use `compare_bias_scenarios` to run 2–10 prespecified rules on the same
analysis, review and assessment batches. Pass the [scenario file](../examples/sensitivity/scenarios.json)
as `comparison`. Each scenario has a distinct name, domains, ratings to omit
and an optional `min_domains` threshold. Reserve `Main` for the original fit.
Put any shared `report_ids` alongside `scenarios`.

After preparing the six PDFs [above](#check-sensitivity-to-risk-of-bias), run

```bash
uv run --no-sync papergraph-meta examples/meta/analysis.json \
  --compare-bias examples/article/review.json examples/sensitivity/scenarios.json \
  --bias examples/sensitivity/pdfs-a.json examples/sensitivity/plan-a.json \
  --bias examples/sensitivity/pdfs-b.json examples/sensitivity/plan-b.json
```

In the [example comparison](../examples/sensitivity/comparison.md), excluding
high-risk studies leaves four. Also excluding studies with some concerns
leaves three, and the interval includes zero. No study has an unclear rating,
so that row explains why the refit was skipped. Report all planned scenarios.

PaperGraph checks each PDF once. An invalid quotation stops the comparison.
A missing judgment blocks only scenarios that use its domain. Use
`--format csv` for one row per fit or `--format json` for the shared evidence,
baseline and individual results. For a forest plot, run the single rule with
`--bias-sensitivity`.

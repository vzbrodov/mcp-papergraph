[PaperGraph](../README.md) · [Setup](setup.md) · [Search](search.md) · [LaTeX](latex.md) · [Reviews](reviews.md) · **Manuscripts** · [Tools](tools.md)

# Write and revise a review article

- [Draft a review article in LaTeX](#draft-a-review-article-in-latex)
- [Include risk-of-bias judgments](#include-risk-of-bias-judgments)
- [Review an edited article](#review-an-edited-article)
- [Revise a reviewed article](#revise-a-reviewed-article)
- [Prepare a journal package](#prepare-a-journal-package)

Run terminal examples from the [local project folder](setup.md#quick-start) unless a step says otherwise.

## Draft a review article in LaTeX

> Use draft_review_article with my completed review, analysis and BibTeX.
> Keep my objective and discussion. Show which report supplied each
> estimate and list the details I still need to verify.

The [example article](../examples/article/main.tex) uses six fictional
studies. Run this command from the repository to reproduce it in a new
directory.

```sh
uv run --no-sync papergraph-article examples/article/article.json \
  examples/article/review.json examples/meta/analysis.json \
  --bibtex examples/article/sources.bib --output my-article --pdf
```

Omit `--pdf` to generate sources without installing TeX. The command
writes `main.tex`, [references.bib](../examples/article/references.bib) and
`manifest.json`. The manifest records screening counts, study-to-report
links, citation keys, numerical results and warnings. Choose a new folder
on each run to preserve edits. The MCP tool returns the same information
and both source files as text. Only the CLI can run TeX.

| Input | What to supply |
| --- | --- |
| [article](../examples/article/article.json) | Give a title and objective. Optionally include an array of authors, background, discussion and a `report_ids` mapping. Use plain text. Set `fictional` to true for demonstrations. |
| [review](../examples/article/review.json) | Include the dataset, criteria and final decisions. Resolve pending records and any retraction flags on included reports first. |
| [analysis](../examples/meta/analysis.json) | Use the same inputs as `meta_analysis`. Each study ID must match an included study in the review. |
| `accepted_csv` or `--accepted` | To use accepted extraction rows, omit `studies` from the analysis. Citations in the study table include the source PDF pages. |
| `bibtex` or `--bibtex` | Optional [source metadata](../examples/article/sources.bib). PaperGraph matches entries by record ID or bibliography key and rebuilds references from literal fields. Check author names, titles, years and formatting. |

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

For [logged searches](reviews.md#combine-searches-and-trace-each-record),
the draft lists each query, date, source and limit. The article folder includes
`search-log.csv`, and the journal package keeps a copy in `checks/` for the authors.
The fictional article example lacks a dated search log. The draft flags this gap.
Verify the search strategy, study independence, risk of bias, source
values and conclusions before submission. Add protocol details, funding
and disclosures as applicable. A selection diagram alone cannot establish
complete PRISMA reporting.

## Include risk-of-bias judgments

> Add my risk-of-bias ratings to the results. Cite the PDF page for each
> judgment, show what is still pending and keep my reasons in a separate CSV.

Start with the [three fictional PDFs](reviews.md#extract-study-data-from-pdfs)
and the [reviewed plan](../examples/bias/reviewed.json). The plan covers two
studies. Four judgments have supporting passages. Both assessments of
missing data are still pending.

```sh
export PAPERGRAPH_PDF_DIR="$PWD/dist/extraction"
uv run --no-sync papergraph-article examples/bias/article.json \
  examples/screening/review.json examples/bias/analysis.json \
  --bias examples/extraction/pdfs.json examples/bias/reviewed.json \
  --output bias-article --pdf
```

The table cites both North Ridge reports for measurement methods. Only
the summer report contributes an estimate. The [author CSV](../examples/bias/risk-of-bias.csv)
lists the question, reason and source pages for each judgment. The manuscript
omits reviewer names, reasons and verbatim passages from the worksheet.

For MCP, pass `bias_input` with the [PDF map](../examples/extraction/pdfs.json)
as `pdfs` and the [assessment plan](reviews.md#assess-risk-of-bias) as `plan`.
For two reviewers, use the [joint plan](reviews.md#compare-risk-of-bias-assessments)
from `reconcile_risk_of_bias`. Disputed or missing judgments appear as pending.
Match the outcome and time point to the analysis. Map up to five reports from
the pooled studies, including the selected report for each study you assess.
Studies outside the batch appear as pending. Reviewers assign ratings.
PaperGraph checks the quoted passages again and leaves study weights unchanged.

Reuse the same `bias_input` for review, revision and journal preparation, or
pass the same `--bias` arguments to `papergraph-peer-review` and `papergraph-submit`.
An altered rating or page requires manual correction. If the source inputs
are missing, the table stays unchecked. Keep the review JSON and
`checks/risk-of-bias.csv` in the [journal package](#prepare-a-journal-package)
for the authors. The [example submission details](../examples/bias/submission.json)
are fictional.

## Review an edited article

> Check my edited article against the screening decisions and original
> analysis. Show the lines where the numbers disagree, flag conclusions
> that need closer reading and map the draft to PRISMA 2020.

Run the offline review on the [fictional draft](../examples/article/main.tex)
to reproduce the [review report](../examples/article/peer-review.md).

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
also [check the claims in the draft](latex.md#check-the-claims-in-a-draft).

## Revise a reviewed article

> Recalculate the results and correct the reported numbers in my
> PaperGraph draft. Preserve my discussion. Show every edit and list
> the findings that still need a decision.

Use the same inputs as `peer_review_article`. The tool reviews the
current source again, so an earlier report or line number cannot apply a
stale change. The CLI writes to a **new directory**. Try this with the
[fictional manuscript containing deliberate errors](../examples/article/with-errors.tex).

```sh
uv run --no-sync papergraph-peer-review examples/article/with-errors.tex \
  examples/article/review.json examples/meta/analysis.json \
  --article examples/article/article.json \
  --references examples/article/references.bib --revise revision-1
```

The default run corrects four fields in this example. It restores the
record count, the order of the two groups, the sign of the pooled estimate
and one study weight. It preserves the discussion. For the
[six-edit example](../examples/article/changes.md), use a fresh directory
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

## Prepare a journal package

> Prepare a local working copy for PLOS ONE using my revised manuscript
> and author details. Keep the figures separate. Show what I need to
> verify before submission.

The [sample manuscript](../examples/journal/revised.tex), author details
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
the [submission details](../examples/journal/submission.json). The tool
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
| `cover-letter.tex`, [cover-letter.txt](../examples/journal/cover-letter.txt), optional `cover-letter.pdf` | Editable letter using supplied author statements. |
| `Fig1.tex`, `Fig2.tex`, … | Separate figure sources when requested. With `--pdf`, each also has a 600 dpi LZW-compressed TIFF. |
| `checks/` | [Checklist](../examples/journal/checklist.md), source review, portal notes, draft PRISMA worksheet and CLI manifest. Keep these working files private. |

The CLI writes `working-package.zip` for the authors. Select the files
requested by the journal individually. Verify the PRISMA candidate lines,
fill in confirmed PDF pages and prepare the journal's required supporting
documents. The status `blocked` marks known problems, including fictional
data. Use `--fail-on-blocker` to exit with status 2 after writing such a
package. The status `author_review` still requires a human decision.

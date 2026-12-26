# PaperGraph

**Find research papers, check what they say and cite them in your draft.**

Ask **Codex** or **Claude Code** a question in plain language. PaperGraph searches
academic databases and shows you the passages and page numbers behind a claim.

<picture>
  <source media="(max-width: 700px)" srcset="docs/images/research-workflow-mobile.svg">
  <img src="docs/images/research-workflow.svg" alt="Search by topic or author, compare a claim with the cited PDF, then get a BibTeX entry and a LaTeX citation.">
</picture>

In this [example check](#does-the-draft-match-the-source), the draft gives a sample size of **18**.
The cited paper reports **17** on page 2.

## Connect from GitHub without a local project folder

PaperGraph runs locally as an [MCP](https://modelcontextprotocol.io/) server.
If you have Git and [uv](https://docs.astral.sh/uv/getting-started/installation/), pick **one** command.
The first start needs internet access.

**Codex**

```sh
codex mcp add papergraph -- uvx --from git+https://github.com/vzbrodov/mcp-papergraph mcp-papergraph
```

**Claude Code**

```sh
claude mcp add --transport stdio --scope user papergraph -- uvx --from git+https://github.com/vzbrodov/mcp-papergraph mcp-papergraph
```

Open a new chat and replace `[your topic]` with your research topic.

> Use PaperGraph to find five papers on [your topic]. Give me the title,
> year and link for each. Format the first one as BibTeX and a LaTeX citation.

PDF reading needs [Poppler](https://poppler.freedesktop.org/).
[Local PDF folders](docs/setup.md#include-local-pdfs) and [Zotero](docs/setup.md#use-your-zotero-library) are optional.

## What you can ask

| Ask in chat | What you get |
| --- | --- |
| [Find recent papers on my topic.](docs/search.md) | Links and BibTeX from arXiv, OpenAlex and Crossref. |
| [Which papers cite both studies?](docs/search.md#map-citations) | A citation map with links to the papers. |
| [Do my numbers match the source?](#does-the-draft-match-the-source) | Passages from the PDF with page numbers. |
| [Screen studies against my criteria.](docs/reviews.md#screen-papers-for-a-systematic-review) | A decision table and a PRISMA flow diagram. |
| [Run a meta-analysis.](docs/reviews.md#run-a-meta-analysis) | A pooled estimate, a forest plot and sensitivity checks. |
| [Draft a review article.](docs/manuscripts.md) | Editable LaTeX, figures and a bibliography. |

## Example results

These examples use fictional papers and data.

### Does the draft match the source?

| [Draft](examples/submission/draft.tex) | [Source](examples/audit/source.tex), page 2 |
| --- | --- |
| The sample included **18** stars. | The sample included **17** stars. |
| The survey **did detect** a second planet. | The survey **did not detect** a second planet. |

The [full report](examples/submission/report.md) also flags a missing BibTeX key and a claim it couldn't check.
See [how to check your own draft](docs/latex.md#check-the-claims-in-a-draft).

### What do six studies show together?

This figure comes from the [LaTeX manuscript](examples/article/main.tex).
Each square represents one study. The diamond shows the pooled estimate and its 95% confidence interval.

![Forest plot from the compiled article. Six studies give a pooled difference of −0.49 K, with a 95% confidence interval from −0.78 to −0.20 K.](docs/images/review-forest-plot.png)

[Study data](examples/meta/analysis.json) · [Sensitivity analysis](examples/meta/sensitivity.md) · [Journal submission checklist](examples/journal/checklist.md)

## More guides

[All MCP tools](docs/tools.md) · [Data and privacy](docs/tools.md#data-and-limits) · [Advanced setup](docs/setup.md) · [More examples](examples/)

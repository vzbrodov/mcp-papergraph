# PaperGraph

**Find papers, check claims against PDFs, and get citations you can paste into LaTeX.**

PaperGraph is a local [MCP](https://modelcontextprotocol.io/) server for **Codex** and **Claude Code**.
Use it to trace citations, screen studies, run a meta-analysis or draft a review article.

<picture>
  <source media="(max-width: 600px)" srcset="docs/images/citation-graph-mobile.svg">
  <img src="docs/images/citation-graph.svg" alt="Two papers on stellar rotation both cite Measuring star rotation. Arrows point to the paper being cited.">
</picture>

Both papers in orange cite *Measuring star rotation*. [Explore the fictional citation map](docs/search.md#map-citations).

## Connect from GitHub without a local project folder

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

Open a new chat and try this request.

> Use PaperGraph to find five papers on asteroid light curves. Give me the title,
> year and link for each. Format the first one as BibTeX and a LaTeX citation.

PDF reading needs [Poppler](https://poppler.freedesktop.org/).
[Local PDF folders](docs/setup.md#include-local-pdfs) and [Zotero](docs/setup.md#use-your-zotero-library) are optional.

## What you can ask

| Ask in chat | What you get |
| --- | --- |
| [Find papers on asteroid rotation.](docs/search.md) | Links and BibTeX from arXiv, OpenAlex and Crossref. |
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

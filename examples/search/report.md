# Study selection

Records found — 4. Duplicates removed — 1.
Reports included — 0. Studies included — 0.

Pending decisions or retrievals — 3.

## Search log

| Batch | Date and time | Source | Query | Limit | Records | Status |
| --- | --- | --- | --- | ---: | ---: | --- |
| 1 | 2026-01-01T12:00:00+00:00 | arxiv | cloud cover summer nights | 2 | 0 | ok |
| 1 | 2026-01-01T12:00:00+00:00 | crossref | cloud cover summer nights | 2 | 2 | at_limit |
| 2 | 2026-01-02T12:00:00+00:00 | openalex | nightly cooling | 2 | 1 | ok |
| 2 | 2026-01-02T12:00:00+00:00 | crossref | nightly cooling | 2 | 1 | ok |
| 2 | 2026-01-02T12:00:00+00:00 | arxiv | nightly cooling | 2 | — | failed |

Records by source — crossref (3), openalex (1), arxiv (0)

- Term and year checks are hints. Only reviewer decisions change the selection.
- This search uses a limited number of results per library.
- Batch 1 — Result limit reached — crossref
- Batch 2 — arxiv failed. Check the saved search.
- The review is still in progress.

## Screening criteria

No term or year filters set.

## Decisions

| ID and title | Action | Reason or study | Flags |
| --- | --- | --- | --- |
| 10.1234/example-lake · Fictional example — Nightly cooling at Pine Lake | pending |  | No abstract |
| local:batch-1-crossref-2 · Fictional example — Evening clouds at Ridge Hill | pending |  | No abstract |
| local:batch-2-crossref-1 · Fictional example — Temperature at dawn in Forest Bay | pending |  | No abstract |

```mermaid
flowchart TD
  %% Adapted from PRISMA 2020 by Page et al. BMJ 2021, 372:n71. CC BY 4.0. Layout and pending counts changed.
  found["Records identified (4)<br/>crossref (3)<br/>openalex (1)<br/>arxiv (0)"]
  style found fill:#193D57,stroke:#193D57,color:#FFFFFF
  found_side["Duplicates removed (1)<br/>Waiting for screening (3)"]
  style found_side fill:#F8EEE5,stroke:#F8EEE5,color:#763B22
  found --> found_side
  screened["Records screened (0)"]
  style screened fill:#E4EFF6,stroke:#E4EFF6,color:#193D57
  found --> screened
  screened_side["Records excluded (0)"]
  style screened_side fill:#F8EEE5,stroke:#F8EEE5,color:#763B22
  screened --> screened_side
  sought["Reports sought (0)"]
  style sought fill:#E4EFF6,stroke:#E4EFF6,color:#193D57
  screened --> sought
  sought_side["Not retrieved (0)"]
  style sought_side fill:#F8EEE5,stroke:#F8EEE5,color:#763B22
  sought --> sought_side
  assessed["Full reports assessed (0)"]
  style assessed fill:#E4EFF6,stroke:#E4EFF6,color:#193D57
  sought --> assessed
  assessed_side["Reports excluded (0)"]
  style assessed_side fill:#F8EEE5,stroke:#F8EEE5,color:#763B22
  assessed --> assessed_side
  included["Studies included (0)<br/>Reports included (0)"]
  style included fill:#13685D,stroke:#13685D,color:#FFFFFF
  assessed --> included
```

Flow adapted from [PRISMA 2020](https://www.prisma-statement.org/prisma-2020-flow-diagram) by Page et al., [BMJ 2021, 372:n71](https://doi.org/10.1136/bmj.n71), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). PaperGraph adds pending decisions and uses a different layout.

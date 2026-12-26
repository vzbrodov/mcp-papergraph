# Independent screening

Both reviewed 8 of 8 unique IDs. Exact matches — 5. Conflicts — 3.
Resolved — 3. Still disputed — 0. Missing one or both decisions — 0.

| ID and title | Reviewer A | Reviewer B | Differences | Resolution |
| --- | --- | --- | --- | --- |
| local:followup · Cloud cover at North Ridge in winter | include · North Ridge | include · Winter | study_id | include · North Ridge |
| local:model · Cloud cover in a simulation | exclude screening · Simulation only | exclude screening · No observations | reason | exclude screening · Simulation only |
| local:lake · Cloud cover near a lake | exclude full text · No field measurements | include · Lake | action, reason, study_id | exclude full text · No field measurements |

# Study selection

Records found — 9. Duplicates removed — 2.
Reports included — 3. Studies included — 2.

Pending decisions or retrievals — 0.

Records by source — Sky Index (4), Field Index (5)

- Term and year checks are hints. Only reviewer decisions change the selection.

## Screening criteria

- Include — cloud cover, nightly cooling
- Exclude — simulation
- From Year — 2020
- To Year — 2024

## Decisions

| ID and title | Action | Reason or study | Flags |
| --- | --- | --- | --- |
| local:north · Cloud cover at North Ridge | include | North Ridge |  |
| local:followup · Cloud cover at North Ridge in winter | include | North Ridge |  |
| local:coast · Cloud cover near the coast | include | Coast |  |
| local:model · Cloud cover in a simulation | exclude screening | Simulation only | Exclusion terms — simulation |
| local:old · Nightly cooling in the valley | exclude screening | Before 2020 | Outside year range |
| local:island · Cloud cover at Island Point | not retrieved | No full text available |  |
| local:lake · Cloud cover near a lake | exclude full text | No field measurements |  |

```mermaid
flowchart TD
  %% Adapted from PRISMA 2020 by Page et al. BMJ 2021, 372:n71. CC BY 4.0. Layout and pending counts changed.
  found["Records identified (9)<br/>Sky Index (4)<br/>Field Index (5)"]
  style found fill:#193D57,stroke:#193D57,color:#FFFFFF
  found_side["Duplicates removed (2)"]
  style found_side fill:#F8EEE5,stroke:#F8EEE5,color:#763B22
  found --> found_side
  screened["Records screened (7)"]
  style screened fill:#E4EFF6,stroke:#E4EFF6,color:#193D57
  found --> screened
  screened_side["Records excluded (2)<br/>Simulation only (1)<br/>Before 2020 (1)"]
  style screened_side fill:#F8EEE5,stroke:#F8EEE5,color:#763B22
  screened --> screened_side
  sought["Reports sought (5)"]
  style sought fill:#E4EFF6,stroke:#E4EFF6,color:#193D57
  screened --> sought
  sought_side["Not retrieved (1)"]
  style sought_side fill:#F8EEE5,stroke:#F8EEE5,color:#763B22
  sought --> sought_side
  assessed["Full reports assessed (4)"]
  style assessed fill:#E4EFF6,stroke:#E4EFF6,color:#193D57
  sought --> assessed
  assessed_side["Reports excluded (1)<br/>No field measurements (1)"]
  style assessed_side fill:#F8EEE5,stroke:#F8EEE5,color:#763B22
  assessed --> assessed_side
  included["Studies included (2)<br/>Reports included (3)"]
  style included fill:#13685D,stroke:#13685D,color:#FFFFFF
  assessed --> included
```

Flow adapted from [PRISMA 2020](https://www.prisma-statement.org/prisma-2020-flow-diagram) by Page et al., [BMJ 2021, 372:n71](https://doi.org/10.1136/bmj.n71), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). PaperGraph adds pending decisions and uses a different layout.

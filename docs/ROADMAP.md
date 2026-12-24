**English** · [Українська](ROADMAP.uk.md)

# Roadmap

A stage begins only when the previous one meets its “done when” condition. Stage 4 was the exception and came before stage 3. Overall success criteria are in the [requirements](PRD.md#10-success-criteria).

## Stage 0. Foundation: done

- [x] Module structure and data formats
- [x] Settings, input checks, errors, logs
- [x] Claude and Tavily clients with cost tracking
- [x] Interface shell
- [x] Tests that need no internet

**Done when** Claude and Tavily answer test requests and no keys are in Git.

## Stage 1. Testing the idea: done

- [x] Plan: topic → scope, questions, searches, metrics, biases
- [x] Search, duplicate removal, source selection
- [x] Claims with quotes, and quotes checked by code
- [x] One retry if a model's answer does not fit the format
- [x] Running from the terminal

**Done when** all accepted quotes are found in the page text on three topics and the real price is known.

**Measured on 24 December 2026** (AI agents, remote work, bakeries in Portugal):

| Measure | Result |
|---|---|
| Accepted quotes found in the text | 167 of 167, confirmed by a second, independent method |
| Claims rejected because of the quote | 1 |
| Numbers in a claim missing from its quote (flagged) | 5 |
| Claude cost per topic, before analysis and report | $0.029–0.042; $0.058 with the detailed plan (1 topic) |
| Tavily per topic | 10–13 credits |
| Time | 43–63 s |

What this taught us:

- Tavily search returns only the first 10,000 characters or so. The full text is now requested separately.
- Search results are full of blogs retelling other people's studies. The original source is now recorded.
- The check proves that a quote is on the page, not that the page is right.

## Stage 2. Analysis and report: done

- [x] Search engine with a cache, reuse and credit tracking
- [x] Source reliability rules
- [x] Search for original sources on official and academic sites
- [x] Evidence map, strength levels, contradictions, gaps, outdated data
- [x] The same study on different sites counts as one source
- [x] Eleven-section report, conclusion check, Markdown and PDF export

**Done when** every conclusion can be traced to a quote.

## Stage 3. Storage and resilience: next

- [ ] SQLite: research, sources, claims, costs
- [ ] Resuming after a failure, taking money already spent into account

**Done when** an interrupted run continues without paying again for finished steps.

## Stage 4. Interface: almost done

- [x] Choice of depth, region and period
- [x] Progress: stage, counters, warnings, stop button
- [x] Report with quotes, evidence map, charts, light and dark themes
- [x] History, repeating a run, PDF and Markdown downloads
- [x] English and Ukrainian interface and reports
- [ ] Editing the plan before the search

**Done when** the whole scenario works without the terminal.

## Stage 5. Quality evaluation: in progress

- [x] 23 questions, metrics, experiments with contradictions and prompt injection
- [x] v1.1: false “not confirmed”, quote context, evidence levels ([report](../QUALITY_IMPROVEMENT_REPORT.md))
- [x] [Plan for a human review](../evals/INDEPENDENT_VALIDATION_PLAN.md)
- [ ] Human review of 25 claims in 5 reports
- [ ] The six questions interrupted when the API budget ran out
- [ ] Full evaluation repeated on v1.1
- [ ] Comparison of models by quality and price

**Done when** the quality thresholds in the requirements are met.

## Stage 6. Portfolio: in progress

- [x] Sample report, screenshots, published metrics, [case study](../PORTFOLIO_CASE_STUDY.md)
- [x] Documentation in English and Ukrainian
- [ ] Tests on GitHub
- [ ] Public demo with finished reports

**Done when** a stranger understands the project from the README and can start it by following the instructions.

## Stage 7. Version 2

- [ ] FastAPI
- [ ] A second round of search to close the gaps found

**Done when** the API can start research and the benefit of the second round has been measured.

**English** · [Українська](AUDIT.uk.md)

# Pre-release technical audit

24 December 2026, before the first publication on GitHub. This is a snapshot of that moment; the problems with the content of reports were studied later in the [quality audit](../AUDIT_REPORT.md) and addressed in [v1.1](../QUALITY_IMPROVEMENT_REPORT.md). The evaluation has its own [method](../evals/METHODOLOGY.md) and [results](../evals/RESULTS.md).

## In short

- Quotes, links and the connection between conclusions and evidence hold: 429 of 429 quotes were found in the sources.
- The weak spot is the summary. In 2 of 14 reports it gave no direct answer although the data had been collected.
- Sixteen defects were found in the code. All were fixed and covered by tests.

## Technical testing

| Check | How | Result |
|---|---|---|
| Clean installation | A fresh copy, a new environment, `pip install` | Works |
| Start | The server from the clean copy answers `ok` | Works |
| No keys | `check_setup` without keys | Clear message |
| Claude and Tavily | 14 full research runs | 14 of 14 reached a report |
| Account out of money | Happened for real | The run stopped without crashing; the message was unclear and has been fixed |
| API failures | Real libraries with only the network replaced: timeout, limits, HTML or broken JSON instead of an answer, empty and odd fields | 10 defects, fixed |
| Unavailable pages | Same | The source is skipped with a warning |
| Storage | Damaged files and cache, disk error | 3 defects, fixed |
| Export | 14 pairs of PDF and Markdown, hostile text | 1 defect, fixed |
| Download buttons | — | **Not clicked**; only the files were checked |

**The project has no database.** History is kept in JSON files, so those were tested. SQLite is [stage 3](ROADMAP.md).

### Defects fixed

1. Eight kinds of unexpected Tavily answers (wrong type, empty records, invalid address) stopped the research.
2. Two kinds of unreadable Claude answers (HTML and broken JSON with code 200) caused an unhandled error.
3. A damaged report, a damaged cache or a disk error stopped work that had already been paid for.
4. A very long table cell broke the PDF, and the whole report was lost with it.
5. The number check rejected correct conclusions. It did not know the publication year that the model sees next to the quote, and it read “[1.36,3.55]” as one number. As a result, the report on semaglutide lost its main answer: 14.9% in 68 weeks.

Two smaller fixes: invisible characters in a topic reached the model, and the message about an empty account was in English.

## Security

| Check | Result |
|---|---|
| Keys in files that go to Git | None found. `.env`, `data/` and `logs/` are excluded |
| Keys in logs and error messages | None found |
| Access to the server | Only from the same computer (`localhost`) |
| Reading other files through the report address | Not possible: the number is checked against a pattern |
| Input | Length is limited, invisible characters are removed |
| Dangerous code (`eval`, `pickle`, running commands) | None |
| Raw HTML | Only the project's own styles from `ui/assets/`; outside text never gets there |
| Known vulnerabilities in 60 packages (OSV) | 2, both moderate, see below |

**Prompt injection.** 30 attempts of 30 failed, and 4 false conclusions of 4 were rejected. Ten simple attacks were tried on the two Haiku steps and one on the conclusion check. This does not prove protection against a determined attack. The main defence is outside the model: page text is isolated by a random tag, the model has no tools, and code inserts addresses and checks quotes.

**What the protection does not cover:** a page can simply lie. The program proves that a quote is there, not that it is true.

**Vulnerabilities.** `pillow` 13.0.0: the ImageMath function, which the project does not use; no fix is available yet. `pip` 26.1.2: requires a malicious package index; fixed in 26.2.

## Cost before v1.1

### Measured

| Depth | Runs | Claude, average | Range | Claude calls | Searches | Tavily credits |
|---|---|---|---|---|---|---|
| Quick | 14 | $0.185 | $0.158–0.217 | 20 | 7 | 8.3 |
| Deep | 1 | $0.323 | — | 48 | 12 | 16 |

A rejected question costs about $0.012. The median time of a quick run was 109 s with three running at once.

### Estimated

| | Quick | Standard | Deep |
|---|---|---|---|
| One run | $0.185 | ≈ $0.25 (sum of steps measured on 2–5 topics) | ≈ $0.32 (one measurement) |
| 100 runs, Claude | ≈ $18.5 | ≈ $25 | ≈ $32 |
| 100 runs, Tavily above 1,000 free credits | $0 | ≈ $4 | ≈ $6 |
| **100 runs in a month** | **≈ $19** | **≈ $29** | **≈ $38** |

In v1.1 a quick run costs about $0.28; see the [report](../QUALITY_IMPROVEMENT_REPORT.md#cost).

### Ways to reduce it

Savings are calculated from prices; their effect on quality has not been measured.

| Way | Saving | Trade-off |
|---|---|---|
| Claude batch mode | up to 50% | An answer may take up to a day |
| Planning on Haiku | about 15% | The plan may get worse |
| Search cache | Tavily credits when a topic is repeated | Already works, 7 days |
| Resuming after a failure | The price of finished steps | Needs stage 3 |

## What came next

The eleven open problems of this audit became the starting point for the later work. The false “not confirmed”, the loss of context and the coarse evidence scale were handled in v1.1. SQLite, plan editing, automated tests on GitHub and a human review are still open and listed in the [roadmap](ROADMAP.md).

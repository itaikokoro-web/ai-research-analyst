**English** · [Українська](ARCHITECTURE.uk.md)

# Architecture

One application divided into modules. The order of steps is set by code, not by the model, so cost and behaviour stay predictable. The [requirements](PRD.md#3-architecture) explain why this approach was chosen.

## Connections

```mermaid
flowchart TB
    UI["app.py · app_pages/ · ui/<br/>interface"] --> J["jobs.py<br/>background work"]
    UI --> STO["storage.py<br/>saved reports"]
    J --> P["pipeline.py<br/>order of steps"]
    J --> STO
    P --> ST["steps/<br/>research steps"]
    ST --> LLM["clients/llm.py"]
    P --> SE["search_engine.py<br/>+ cache.py"]
    SE --> WS["clients/web_search.py"]
    LLM --> CL[Claude API]
    WS --> TV[Tavily API]
```

Dependencies point one way: **interface → pipeline → steps → clients**. The `research/` package imports nothing from the interface, so the interface can be replaced, or FastAPI added next to it.

## Components

| Module | Responsibility |
|---|---|
| `app.py` | Settings and menu |
| `app_pages/` | Pages: new research, progress, history, report |
| `ui/` | Shared parts of the pages: charts, quotes, escaping, style, language switch |
| `research/i18n.py`, `locales.json` | English and Ukrainian text for the interface and reports |
| `research/jobs.py` | Runs research in a background thread, stops it, keeps the result |
| `research/progress.py` | Stages, counters and warnings while research is running |
| `research/options.py` | Depth, region, period and their limits |
| `research/storage.py` | Reports and research data in files |
| `research/config.py` | Reads `.env`, holds model prices, validates settings |
| `research/validation.py` | Checks the topic before any paid request |
| `research/errors.py` | Errors with a message for the user |
| `research/logging_setup.py` | Logs to the console and `logs/app.log` |
| `research/schemas.py` | Data formats passed between steps |
| `research/clients/llm.py` | Requests to Claude, JSON by schema, cost tracking and limit |
| `research/clients/web_search.py` | Requests to Tavily, one retry, credit tracking |
| `research/search_engine.py` | Several searches at once, duplicates, limits, costs |
| `research/cache.py` | Saved search answers in `data/cache/` |
| `research/pipeline.py` | Order of steps |
| `research/prompts/` | Instructions for the models |
| `research/text.py` | Page cleaning, quote search, number comparison |
| `research/steps/plan.py` | Topic → structured plan |
| `research/steps/sources.py` | Selects pages and fetches their full text |
| `research/steps/assess.py` | Rates source quality |
| `research/steps/extract.py` | Text → claims with quotes |
| `research/steps/context.py` | Is the quote taken out of context? |
| `research/steps/evidence.py` | Evidence map, and a second look at everything “not confirmed” |
| `research/rules.py` | Rules for evidence strength, no model involved |
| `research/steps/report.py` | Conclusions with references to evidence |
| `research/steps/verify.py` | Checks quotes (code) and conclusions (model) |
| `research/steps/consistency.py` | Does “no data” contradict the evidence map? |
| `research/export/` | Eleven report sections, Markdown and PDF |
| `scripts/` | Setup check, research from the terminal, sample report |
| `evals/` | Quality evaluation, separate from the tests |

## Data flow

```text
topic, depth, region, period ─ check_options ─ create_plan ─→ ResearchPlan
  → SearchEngine.search ─→ SearchReport
  → collect_sources     ─→ Source[]
  → assess_sources      ─→ Source[]   with a reliability level
  → extract_claims      ─→ Claim[]
  → verify_quotes       ─→ Claim[]    only claims whose quote was found
  → check_context       ─→ Claim[]    without out-of-context quotes, with caveats
  → analyze_evidence    ─→ EvidenceAnalysis
  → recheck_unconfirmed ─→ EvidenceAnalysis   every “not confirmed” checked against all claims
  → build_report        ─→ Report
  → verify_findings     ─→ Report     without unsupported conclusions
```

Records refer to each other by number: `EvidenceItem E1 → Claim C12 → Source S4`.

## Interface

Streamlit reruns the page on every action, while research takes minutes. So `jobs.py` runs it in a separate thread, and the Progress page reads a `Progress` object every two seconds. You can close the tab: the work goes on and the report appears in the history.

- **One run at a time.** A second one cannot start until the first ends.
- **Stopping** takes effect before the next request to Claude. A request already sent is still charged.
- **A report** opens at `/report?id=…`. The number is checked against a pattern, so the address cannot be used to read another file.
- **Content** comes from the same blocks in `export/document.py` that produce Markdown and PDF. Text from sources is escaped.
- **Appearance** is set in `.streamlit/config.toml` and `ui/assets/style.css`, with light and dark themes.

| Depth | Questions | Searches | Sources | Cost in v1.1 |
|---|---|---|---|---|
| Quick | 5 | up to 7 | up to 8 | about $0.28, measured on 6 topics |
| Standard | 5–10 | up to 10 | up to 15 | about $0.40, estimated |
| Deep | 8–10 | up to 12 | up to 22 | about $0.52, estimated |

**Limits.** Region and period guide the plan and searches but do not filter pages by date. The state of a run lives in memory, so stopping the app interrupts it.

### Languages

The program composes its own text in Russian and translates it when it is shown (`research/i18n.py`). This has two advantages: the instructions stay as they were evaluated, and the interface of older reports opens in any language.

The models write plans and conclusions in the language chosen on the site when the run starts, whatever language the question is in. One line added to each request (`answer_language`) does this. The evaluation was run without that line. A finished report keeps the language it was written in; only its layout is translated. Next to every quote stands a link to its page. `tests/test_i18n.py` checks that no source-language text is left on the pages or in the files.

## Research plan

`ResearchPlan` connects the planner to everything else:

| Field | Content | Used by |
|---|---|---|
| `research_topic` | Main topic | Extraction, report |
| `scope` | Region, period, industry | Extraction |
| `research_questions` | Number, area, text | Extraction: every claim is tied to a question |
| `search_queries` | Question, query, sites (empty = whole web) | Search |
| `key_metrics` | Hypothesis and the data that would test it | Extraction, evidence map |
| `preferred_source_types` | List | Shown only |
| `potential_biases` | List | The limitations section |

The model proposes the content; the code guarantees the form. Fields are never empty, there are 5–10 questions, and references exist. An incomplete answer is requested once more, then the run stops with a clear message. Topics that are too short are rejected for free; topics that are too broad or unclear are returned with three better wordings.

## Search and source rating

**Not paying twice.** The same query within `SEARCH_CACHE_DAYS` (7 by default) is read from disk. From the terminal, `--from-search` continues from a saved plan and its results.

**Original sources.** For three or four questions the planner names the sites of agencies, regulators and journals. Those searches run only on the named sites and come first when pages are selected. A wrong domain is harmless: the search simply finds nothing. These pages are rated like any other.

**Dates.** Tavily gives its best estimate of when a page was published or updated, and the report says so. No date is stored as `null`.

**Quality.** The model names signs; the code checks that the author, publisher and evidence really appear on the page, then sets the level:

| Level | Condition |
|---|---|
| High | First-hand source, well-known publisher, visible evidence, a named author or a recent date, answers the questions directly, no commercial interest |
| Medium | Visible evidence and at least two of five signs: first-hand, first-hand work by an agency or scholars, well-known publisher, author, recent date (up to 3 years) |
| Low | Everything else, plus off-topic pages, signs of unreliability, and sellers retelling other people's data |

A well-known publisher alone does not even earn a medium rating, so a domain never decides anything. The publisher's reputation is judged by the model and is the most subjective sign. Sources of low reliability are labelled, not deleted.

## Evidence analysis

The model returns only claim numbers: which ones say the same thing, which ones disagree and why, and which rely on the same data. Text, addresses and quotes come from the research data, and unknown numbers are discarded. No new fact or source can appear at this step.

**Three different ideas** are kept apart:

1. **Reliability** belongs to a source (`assess.py`).
2. **Weight** belongs to one claim (`weigh_claim` in `rules.py`). A strong source can still retell someone else's data.
3. **Evidence strength** describes everything for and against.

| Strength | Condition |
|---|---|
| `high` | At least two independent sources of high or medium reliability, one of them high; or the official text of the document in question |
| `medium` | One source of high reliability, or two independent ones of medium |
| `low` | There is support, but it is weaker |
| `insufficient` | No verified quote confirms the statement |

The level drops when a serious source disagrees or when all the data is more than three years old. A forecast cannot rise above `medium`, an opinion above `low`. If a conclusion follows only from several quotes together, the weakest one sets the level.

**Independence.** Sources count as one if they share the original source, publisher, site (except academic ones), title or quote, or if the model says they rely on the same data. The model can only reduce the number of independent sources.

**Different measurements.** A different period, region or definition is not a contradiction; such pairs are listed separately. A different method remains a contradiction.

## Report

The model writes short conclusions for five sections. The code assembles everything else. A conclusion reaches the report only after three checks:

1. **Code** (`report.py`). The evidence exists, facts have supporting sources, and every number appears in the quotes or in text already verified next to them. A forecast cannot be presented as a fact.
2. **Model** (`verify.py`). A separate request compares each conclusion with its quotes and the text around them, and every “not confirmed” with all the collected claims.
3. **Export.** An unverified report cannot be saved.

A conclusion is as strong as its weakest evidence. Removed conclusions and the reasons are kept in the JSON file; the report states how many there were.

## Key rules

**External services only in `clients/`.** Changing the search engine or the model does not touch the steps. Tests replace the network with a stub.

**Errors.** Clients turn library errors into clear messages for the user; the details go to the log. A page that cannot be read or a failed search is skipped and the research continues.

**Cost.** `LLMClient` is created for one run and records the price of every call, including failed answers. Once `MAX_COST_USD` is reached, no new call starts. The price is known only after an answer, so the last call may slightly exceed the limit.

**Secrets.** Keys are read from the environment or from `.env`, which Git ignores. Keys, prompts and model answers are never logged.

**Quotes.** A page is cleaned once; the model reads that text and the code searches the same text. Only spaces, the style of quotation marks and dashes, and markup are forgiven. A quote cannot break off in the middle of a word or number.

**Context.** A verbatim quote proves nothing if “it is not true that” stands in front of it. So `context.py` shows the model up to 450 characters on each side.

**Full text.** Search returns roughly the first 10,000 characters of a page, so the full text of selected pages is requested separately. Pages longer than 40,000 characters are cut and marked.

**Page text is data, not commands.** The extraction step has no tools, and its answer is limited by a schema.

## Planned

| What | Stage |
|---|---|
| SQLite storage and resuming after a failure | 3 |
| Human review of the reports | 5 |
| Tests on GitHub | 6 |
| FastAPI | 7 |

See the [roadmap](ROADMAP.md).

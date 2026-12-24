**English** · [Українська](PRD.uk.md)

# Requirements, architecture and plan

Version 0.1, approved on 23 December 2026, before development began. This is the original plan, kept as it was agreed, so some details differ from what was built. For the current state, see [Architecture](ARCHITECTURE.md) and [Roadmap](ROADMAP.md).

## Main decisions

| Question | Decision | Why |
|---|---|---|
| Agent or pipeline? | A pipeline of fixed steps; the model is called inside them | Predictable cost, errors are easy to locate, each step can be tested alone |
| Who is responsible for honest links? | Code, not the model | The model refers only to record numbers; the program inserts addresses and quotes |
| Models | Haiku 5.5 for bulk work, Sonnet 5.6 for analysis | About $0.32 per research |
| Search | Tavily, free plan | Returns page text as well as links |
| Interface | Streamlit | Written in Python, no separate front end |
| FastAPI | After the MVP | In the first version nothing but our own interface would use it |
| Storage | SQLite | One file, no server |

## 1. Product

### Problem

A chat with a language model gives a smooth answer quickly. The reader cannot easily tell where each number came from, what is fact and what is forecast, or what the sources really say. Manual research is more reliable but takes hours.

### Product

The user asks a question. The system finds sources, extracts claims with verbatim quotes, compares them and produces a report in which every important conclusion can be checked in one click.

**The main difference from a chat is traceability.** The path “conclusion → claim → quote → source” is stored and visible.

### Users

- **An analyst, product manager or consultant** who needs a quick first picture of a market or topic.
- **A recruiter or technical interviewer** who looks at the project in a portfolio and should understand within minutes what is inside and why it can be trusted.

### Main scenario

1. The user enters a topic.
2. The system suggests 5–10 research questions and search queries.
3. The user edits or confirms the plan. Until then, almost nothing is spent.
4. The system searches and analyses, showing progress.
5. The user reads the report, opens conclusions down to the quotes and exports it.
6. The research stays in the history.

### What a report contains

- A short answer and the level of confidence
- Conclusions on every question, with links
- Labels: fact, estimate, forecast, opinion
- Contradictions: who says what, and what may explain it
- Gaps: where evidence was not found
- A table of sources with date, type and an explained reliability rating

### What the product does not do

- It does not bypass paywalls or logins.
- It gives no personal investment, medical or legal advice.
- It does not guarantee the truth. It shows what the sources say and how convincing they are.

## 2. Requirements

### Functional

| ID | Requirement | MVP |
|---|---|---|
| F1 | Accept a topic in Russian or English; report in the language of the request | Yes |
| F2 | Split the topic into 5–10 questions and up to 10 searches; determine region, period, industry and the data needed; ask to clarify a topic that is too broad | Yes |
| F3 | Let the user edit the plan before the start | Yes |
| F4 | Find sources, remove duplicates, limit pages per site | Yes |
| F5 | Store the source text, address, publication date and access date | Yes |
| F6 | Extract claims with a verbatim quote, a type and the period of the data | Yes |
| F7 | Check in code that the quote is in the stored text | Yes |
| F8 | Rate source reliability by clear rules | Yes |
| F9 | Find contradictions and gaps | Yes |
| F10 | Build a report in which every substantial conclusion is linked to claims | Yes |
| F11 | Check that a quote really supports the conclusion | Yes |
| F12 | Keep history and resume interrupted research | Yes |
| F13 | Export to Markdown | Yes |
| F14 | Show the cost and number of requests of each research | Yes |
| F15 | A second search round to close gaps | v2 |
| F16 | HTTP API on FastAPI | v2 |
| F17 | Upload of the user's own PDFs | v2+ |

### Non-functional

| ID | Requirement | Target |
|---|---|---|
| N1 | Cost of one research | Up to $0.50, with a hard limit in the settings |
| N2 | Cost per month | Up to $20 |
| N3 | Duration | Up to 5 minutes (a hypothesis to be measured) |
| N4 | Resilience | An unavailable page does not stop the research; the result of every step is saved |
| N5 | Transparency | Every model call is recorded: step, model, tokens, price, error |
| N6 | Security | Keys only in `.env`, never in Git |
| N7 | Readable code | One pipeline step per file; plain Python without heavy frameworks |
| N8 | Testability | The main tests run on saved answers, without internet or cost |

### How honesty is enforced

| Requirement | Mechanism |
|---|---|
| Do not invent sources | The model returns a source number, the code inserts the address. An unknown number is rejected |
| Do not invent quotes | The code searches for the quote in the stored text. If it is missing, the claim is dropped |
| Do not distort numbers | The code checks that a number in the claim is present in the quote and flags mismatches |
| Tell facts from forecasts | A mandatory type: fact, estimate, forecast, opinion |
| Give the date | Publication date and data period are stored separately. If there is no date, the report says “unknown” |
| Do not rely on one weak source | Confidence is calculated by rules in code |
| Show missing data | “Not enough data” is an acceptable and expected result |

**Confidence rules** (basis; the current version is in [Architecture](ARCHITECTURE.md#evidence-analysis)):

| Level | Condition |
|---|---|
| High | At least 2 independent sources, one of them highly reliable, no unresolved contradictions |
| Medium | One highly reliable source or 2 independent ones of medium reliability |
| Low | Any other case with at least one confirmation, and any unresolved contradiction |
| Not enough data | No verified claims |

**Independence matters.** Ten articles retelling one report are one source. That is why a claim has an “original source” field.

**Source reliability** is high, medium or low, with an explanation. The model names the signs, the code calculates the level. A score like “87 out of 100” is never shown: such precision would be false.

## 3. Architecture

A **modular monolith**: one application divided into independent parts. Microservices would add work without benefit.

```mermaid
flowchart TB
    U[User] --> UI[Streamlit: interface]
    UI --> P[Pipeline: order of steps, limits, retries]
    P --> S1[Planning]
    P --> S2[Search and selection]
    P --> S3[Extraction]
    P --> S4[Comparison]
    P --> S5[Report]
    P --> S6[Verification]
    S1 & S3 & S4 & S5 & S6 --> LLM[LLM client]
    S2 --> SC[Search client]
    LLM --> C[Claude API]
    SC --> T[Tavily API]
    P --> DB[(SQLite)]
    UI --> DB
    API[FastAPI, v2] -.-> P
```

| Component | Why it is needed |
|---|---|
| **Streamlit** | Topic, plan editing, progress, report, history |
| **Pipeline** | Runs steps in order, saves each result, watches the budget, allows resuming |
| **LLM client** | The only place that calls Claude: prices and errors are handled here, and the model can be changed without touching the steps |
| **Search client** | The only place that calls Tavily; can be replaced with Brave |
| **Pydantic schemas** | Describe the JSON a model must return and validate it |
| **Verification rules** | Ordinary code: quotes, numbers, source numbers, confidence |
| **SQLite** | History and the chain of evidence |
| **Prompts in separate files** | Visible, easy to change and tracked in Git |

### Why not an autonomous agent

An agent decides for itself what to look for and when to stop. That is flexible, but the cost is unpredictable and errors are hard to reproduce. Here the sequence is known in advance, so code should control it. Agent-like behaviour will appear in v2 where it helps: the system will see a gap and decide what to look for, in at most one extra round.

### Alternatives

| Instead of | Considered | Decision |
|---|---|---|
| Direct API calls | LangChain, LangGraph | No. They hide what the project is meant to teach and add a layer to debug |
| Tavily | Claude's built-in web search | Simpler, but $10 per 1,000 searches plus tokens, and less control over the text that quote checks depend on |
| Tavily | Brave Search API | A fallback: $5 per 1,000 requests, $5 credit a month. Page text would have to be fetched separately |
| SQLite | PostgreSQL | No. One user, no need for a server |
| SQLite | Vector database | No. The claims of one research fit in the model's context |
| Streamlit | React | No. A second language and a separate build |
| Claude | Free or local models | Possible later through the LLM client. Stable JSON and analysis quality matter more at the start |

## 4. Data flow

```mermaid
flowchart LR
    A[Topic] --> B[Plan]
    B --> C{Confirmed by the user?}
    C -->|edits| B
    C -->|yes| D[Sources and their text]
    D --> E[Claims and quotes]
    E --> F{Quote in the text?}
    F -->|no| X[Rejected and logged]
    F -->|yes| G[Comparison]
    G --> H[Draft report]
    H --> I{Does the quote support it?}
    I -->|no| J[Conclusion removed or softened]
    I -->|yes| K[Report]
    J --> K
```

| Step | Input | Done by | Output |
|---|---|---|---|
| 1. Plan | Topic | Sonnet | Questions, searches, scope |
| 2. Search | Up to 10 queries | Tavily | Pages found |
| 3. Selection | Pages found | Code | Up to 15 sources from different sites, no duplicates |
| 4. Extraction | Text of each page | Haiku | Claims, quotes, signs of reliability |
| 5. Quote check | Claims and text | Code | Only confirmed claims |
| 6. Comparison | Claims | Sonnet | Agreement, contradictions, gaps |
| 7. Confidence | Groups and reliability | Code | A level for each conclusion |
| 8. Report | Results of steps 6–7 | Sonnet | Conclusions with claim numbers |
| 9. Conclusion check | Conclusion and quote pairs | Sonnet and code | Confirmed, partly, not confirmed |

When comparing, the model must tell a real contradiction from an apparent one: different years, regions, currencies or market definitions.

### Sample claim (invented data)

```json
{
  "id": "C12",
  "source_id": "S4",
  "statement": "The EU market for X was estimated at EUR 10 billion in 2025",
  "quote": "the EU market for X was estimated at EUR 10 billion in 2025",
  "type": "estimate",
  "data_period": "2025",
  "original_source": null
}
```

### SQLite tables

| Table | Content |
|---|---|
| `studies` | Topic, status, current step, cost, final report |
| `questions` | Research questions and searches |
| `sources` | Address, title, dates, text, reliability and its reasons |
| `claims` | Claim, quote, type, period, result of the check |
| `evidence` | Statement, type, strength, explanation |
| `evidence_claims` | Which claims support it and which contradict it |
| `llm_calls` | Model, tokens, price, time, error |

`evidence_claims` is the key table: it is what makes a report verifiable.

## 5. APIs and services

| Service | Purpose | Price | Needed for the MVP |
|---|---|---|---|
| **Claude API** | Planning, extraction, analysis | Per token; minimum purchase $5, no free plan | Yes |
| **Tavily** | Search and page text | 1,000 credits a month free, no card | Yes |
| **GitHub** | Version control, portfolio, automated tests | Free | Yes |
| **Streamlit Community Cloud** | Public demo | Free; the app sleeps after 12 hours without visits | Stage 6 |

**Python libraries:** `anthropic`, `tavily-python`, `pydantic`, `streamlit`, `python-dotenv`, `pytest`. SQLite needs only the built-in `sqlite3`. Version 2 will add `fastapi` and `uvicorn`.

**Technical note:** Claude's built-in Citations cannot be combined with strict JSON output. The project needs JSON, so its own code verifies the quotes.

## 6. Project structure

The current structure is described in [Architecture](ARCHITECTURE.md). `tests` answers “does the code work?”, `evals` answers “is the result good?”. For AI products these are different questions.

## 7. Cost

### Prices per million tokens

| Model | Input | Output | Role |
|---|---|---|---|
| Haiku 5.5 | $0.10 | $0.50 | Extraction and source rating (requests up to 100,000 tokens) |
| Sonnet 5.6 | $2 | $10 | Plan, comparison, report |
| Opus 5.6 | $4 | $20 | For comparison during evaluation |

### Cost of one research

Standard depth, measured step by step on 24 December 2026, before v1.1:

| Step | Topics measured | Model | Price |
|---|---|---|---|
| Plan | 5 | Sonnet | $0.033 |
| Extraction, 15 pages | 2 | Haiku | $0.042 |
| Source rating | 3 | Haiku | $0.015 |
| Comparison | 2 | Sonnet | $0.064 |
| Report | 2 | Sonnet | $0.055 |
| Conclusion check | 2 | Sonnet | $0.038 |
| **Total** | | | **$0.247** |
| **With a 30% margin for retries** | | | **≈ $0.32** |

### Options

| Analysis model | Per research, with margin | Research runs for $20 |
|---|---|---|
| Haiku 5.5 | ≈ $0.07 | About 76, limited by Tavily |
| **Sonnet 5.6 (recommended)** | **≈ $0.32** | **about 62** |
| Opus 5.6 | ≈ $0.73 | about 27 |

**Tavily:** up to 13–15 credits per research, so about 66–76 runs a month for free.

### Protection against overspending

1. Prepaid Claude API without automatic top-up.
2. A limit per research in code, checked before every call.
3. Tavily without pay-as-you-go: when the credits run out, requests simply stop.
4. Development on saved answers, debugging on Haiku.

## 8. Risks

| Risk | Likelihood | Impact | Response |
|---|---|---|---|
| A quote is real but does not support the conclusion | High | High | Separate check, manual sample, quotes visible in the interface |
| Market forecasts come from promotional press releases | High | High | Commercial interest is considered; no method, no high rating |
| Many reprints of one report | High | High | “Original source” field, counting independent sources |
| Apparent contradictions caused by different definitions | High | Medium | Compare period, region, currency and definition |
| A page is unavailable, empty or paywalled | High | Medium | Skip it, log the reason, take the next one |
| Unknown date (a beta feature in Tavily) | High | Medium | Say “unknown” |
| Malicious instructions on a page (prompt injection) | Medium | High | Page text is passed as data; the extraction step has no tools; output is limited by a schema |
| A long page is cut and something important is lost | Medium | Medium | A limit per page and a visible note |
| JSON does not match the schema, or the model refuses | Low | Medium | One retry, then a clear error |
| Prices, limits or APIs change | Medium | Medium | Clients are isolated, versions pinned |
| Strangers spend the budget through a public demo | High if published | High | Publish only finished research; new runs behind a password |
| Copyright | Medium | Medium | Short quotes and links; full texts are not published |
| The project keeps growing | High | High | New features only after the MVP criteria are met |

## 9. Development plan

Each stage ends with something that works. The next one starts when the last column is true.

| Stage | What | What it teaches | Done when |
|---|---|---|---|
| **0. Foundation** | Structure, environment, keys, Git | Virtual environment, `.env`, Git | One test request to Claude and Tavily works; no keys in Git |
| **1. Testing the idea** | Topic → plan → search → claims with quotes, in the terminal | API, JSON, Pydantic, prompts | On 3 topics all accepted quotes are found; the real price is known |
| **2. Analysis and report** | Reliability, contradictions, confidence, report, check | LLM chains, rules and models together | Every conclusion can be traced to a quote |
| **3. Storage and resilience** | SQLite, resuming, spending limit | Databases, error handling | Interrupted research continues without paying again |
| **4. Interface** | Plan editing, progress, report, history, export | Streamlit | The whole scenario works without a terminal. **MVP ready** |
| **5. Quality evaluation** | 10 test topics, metrics, model comparison | Evaluating AI systems | The criteria in section 10 are met |
| **6. Portfolio** | README, diagram, examples, automated tests, demo | GitHub Actions, publishing | A stranger understands and starts the project |
| **7. v2** | FastAPI, second search round | REST API, agent-like behaviour | The API starts research; the benefit of the second round is measured |

Stage 1 is the riskiest: it tests whether useful and accurate claims can be extracted from real pages. That is why the interface and the database come later.

## 10. Success criteria

### Quality (on 10 test topics)

The topics must include a disputed one, one with outdated data and one with almost no data.

| Criterion | Threshold |
|---|---|
| Addresses in the report come from real search | 100% |
| Quotes are in the stored text word for word | 100% |
| Substantial conclusions are linked to claims | 100% |
| A conclusion is really supported by its quote (50 pairs checked by hand) | At least 90% |
| The claim type is correct (50 checked by hand) | At least 85% |
| Planted contradictions are found | At least 4 of 5 |
| On a topic without data the system admits the lack of evidence | Yes |

### Product

- 9 of 10 runs finish without manual help.
- The average price is at most $0.50.
- The report can be read without knowing how the system works.

### Portfolio

- A public repository with a README, a diagram and 3 sample reports.
- Metrics are published, including failures.
- The author can explain the data flow, the role of each component and the choice of a pipeline over an agent.

## 11. Recommended MVP

**A local Streamlit application with a nine-step pipeline, Claude, Tavily and SQLite.** These are stages 0–4.

| Included | Not included |
|---|---|
| Three depths; standard means 5–10 questions, 10 searches, 15 sources | Custom settings for every limit |
| Plan editing | A conversation with the report |
| Quotes checked by code, conclusions by a model | A second search round |
| Contradictions, gaps, confidence | FastAPI, Docker, user accounts |
| History, Markdown and PDF export, cost tracking | Vector database, several agents |

### Why start here

1. **It tests the main thing first.** The value lies in evidence, so quote checks and contradictions belong in the first version. Without them this would be one more tool that retells web pages.
2. **It fits the budget.** About $0.32 per research.
3. **It is manageable for learning.** Plain Python, one process, and every step can be opened and understood.
4. **Nothing has to be rewritten.** The pipeline knows nothing about the interface, so FastAPI can later use the same code.
5. **It is easy to defend.** There is a clear answer to “why no agent and no LangChain” and measurable evidence of quality.

## Sources

- [Claude API pricing](https://platform.claude.com/docs/en/about-claude/pricing)
- [Structured outputs and their incompatibility with Citations](https://platform.claude.com/docs/en/build-with-claude/structured-outputs)
- [Tavily credits](https://docs.tavily.com/documentation/api-credits)
- [Tavily search parameters](https://docs.tavily.com/documentation/api-reference/endpoint/search)
- [Brave Search API pricing](https://api-dashboard.search.brave.com/documentation/pricing)
- [Streamlit Community Cloud limits](https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app)

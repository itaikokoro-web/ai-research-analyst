**English** · [Українська](README.uk.md)

# AI Research Analyst

**Ask a question and get a research report where every conclusion can be traced to a verbatim quote on a real page.**

**[Project page](https://itaikokoro-web.github.io/ai-research-analyst/)** · [Case study](PORTFOLIO_CASE_STUDY.md) · [Sample report](examples/report.pdf)

![Research report with quotes in the margin](docs/images/en/report.jpg)

Ask a chatbot for a market overview and you get a smooth answer. What you do not get is an easy way to tell which numbers are real. AI Research Analyst keeps the whole chain visible:

```text
conclusion → claim → verbatim quote → source
```

- **Links come from code, not from the model.** The model refers to sources by number and cannot invent an address.
- **Every quote is matched against the page** and shown with a link to its site. If the quote is not there, the claim is dropped.
- **Disagreement is shown, not smoothed over.** Each report has a section on contradictions.
- **“Not enough data” is an acceptable answer.** The app says so instead of filling the gap.

> **Status:** a working prototype. It takes a topic all the way to a PDF report. Its [limitations](#limitations) are listed below.

## A look inside

| New research | Evidence map | Contradictions |
|---|---|---|
| ![Start page](docs/images/en/home.jpg) | ![Evidence map](docs/images/en/evidence.jpg) | ![Contradictions](docs/images/en/contradictions.jpg) |

The first two show a real run made with version 1.0. The contradictions tab shows the sample report, whose data is made up. You can open that sample as [Markdown](examples/report.md) or [PDF](examples/report.pdf).

The interface and the report layout come in English and Ukrainian, with a switch in the header. The answer follows the language of the site, whatever language you ask in.

## How it works

```mermaid
flowchart LR
    A[Question] --> B[Plan]
    B --> C[Web search]
    C --> D[Source rating]
    D --> E[Claims with quotes]
    E --> F[Context check]
    F --> G[Evidence map]
    G --> H[Report]
    H --> I[Conclusion check]
```

The order of steps is fixed in code. The model reads and writes; the code verifies quotes and numbers, calculates evidence levels and inserts links. This keeps the cost predictable and makes it easy to find the step where something went wrong. More in [Architecture](docs/ARCHITECTURE.md).

## Results

The first evaluation covered 14 quick research runs on topics the prompts had not been tuned for (24 December 2026):

| What was measured | Result | Judged by |
|---|---|---|
| Quotes found in the source text | 429 of 429 | code |
| Planted contradictions found | 12 of 12, no false alarms | code |
| Simple attacks through page text blocked | 30 of 30 | code |
| Conclusions fully supported by their quotes | 53 of 56 | AI |
| Sources that directly answer the question | 84 of 112 | AI |

**No person has reviewed the reports yet.** The last two rows are an AI model's opinion, and six of the 23 planned questions were not run. [Method](evals/METHODOLOGY.md) · [All results](evals/RESULTS.md) · [Plan for a human review](evals/INDEPENDENT_VALIDATION_PLAN.md)

An audit then found serious weaknesses, such as reports claiming “not confirmed” when the data was there. Version 1.1 fixes them. [What changed and how it was checked](QUALITY_IMPROVEMENT_REPORT.md).

A quick run in v1.1 costs about **$0.28** and takes about two minutes.

## Technology

Python 3.14 · Claude API (Sonnet 5.6 and Haiku 5.5) · Tavily search · Pydantic · Streamlit · fpdf2 · pytest

## Installation (Windows, PowerShell)

You need [Python](https://www.python.org/downloads/) (tested on 3.14.6) and Git. Run the commands in the project folder.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Open `.env` and add your keys. Git ignores this file.

| Key | Where to get it | Price |
|---|---|---|
| `ANTHROPIC_API_KEY` | [Claude Console](https://platform.claude.com/settings/keys) | Prepaid, from $5 |
| `TAVILY_API_KEY` | [Tavily](https://app.tavily.com) | 1,000 credits a month for free |

On macOS and Linux, use `.venv/bin/python` instead of `.\.venv\Scripts\python.exe`.

## Running the app

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

The app opens at http://localhost:8501. Type a question, choose the depth and press **Start research**. A run takes 2–4 minutes and costs roughly $0.30–0.55. The report opens by itself and stays in the history.

### From the terminal

```powershell
# Check the setup, free
.\.venv\Scripts\python.exe -m scripts.check_setup

# The same plus one real request to each model and to Tavily (under $0.01)
.\.venv\Scripts\python.exe -m scripts.check_setup --live

# Run a research: about $0.40 and up to 15 Tavily credits
.\.venv\Scripts\python.exe -m scripts.run_research "Does remote work raise productivity?"

# Only the research plan as JSON: about $0.03, no Tavily
.\.venv\Scripts\python.exe -m scripts.run_research "When will green hydrogen be cheaper than grey in the EU?" --plan-only

# Plan, search and source rating, without evidence analysis
.\.venv\Scripts\python.exe -m scripts.run_research "Topic" --search-only

# Continue from a saved search
.\.venv\Scripts\python.exe -m scripts.run_research --from-search data\searches\FILE.json

# Rebuild the report from finished research: about $0.15, no Tavily
.\.venv\Scripts\python.exe -m scripts.run_research --from-run data\runs\FILE.json

# Build the sample reports, free
.\.venv\Scripts\python.exe -m scripts.build_example

# Tests: no internet, keys or cost
.\.venv\Scripts\python.exe -m pytest
```

Stop the app with `Ctrl+C`. Reports are saved in `data/reports/`, research data in `data/runs/`, searches in `data/searches/` and logs in `logs/app.log`. Tavily answers are reused for 7 days (`SEARCH_CACHE_DAYS`). `APP_LANGUAGE` in `.env` sets the language of saved files and terminal output: `en` or `uk`.

## Limitations

- A quote proves that a page says something, not that it is true.
- The conclusion check is strict and sometimes removes a correct statement.
- On topics with weak sources, almost everything is rated “low”.
- Nobody has tested how the app handles an invented subject or a question built on a false premise.
- Answering in the language of the site is covered by tests but has not been tried in a full run with real models yet.
- Region and period guide the search but do not filter out pages.
- An interrupted run cannot be resumed, and the plan cannot be edited before the search.
- One run at a time, one user, one computer. There is no login.

## Documentation

- [Case study](PORTFOLIO_CASE_STUDY.md): the project in one read
- [Architecture](docs/ARCHITECTURE.md): components and how they connect
- [Quality improvement report](QUALITY_IMPROVEMENT_REPORT.md): what v1.1 fixed and the evidence
- [Quality audit](AUDIT_REPORT.md) and [pre-release audit](docs/AUDIT.md): problems found, with file and line
- [Requirements](docs/PRD.md) and [roadmap](docs/ROADMAP.md)

The prompts and internal messages are in Russian, the language the project was developed in. The quality checks were run on those prompts, so they were not translated.

## License

[MIT](LICENSE)

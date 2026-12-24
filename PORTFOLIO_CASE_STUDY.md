**English** · [Українська](PORTFOLIO_CASE_STUDY.uk.md) · [Project page](https://itaikokoro-web.github.io/ai-research-analyst/)

# Case study: AI Research Analyst

*A research assistant that has to show its evidence.*

**Role:** product direction, requirements, acceptance · **Code:** written by an AI assistant to those requirements · **Stage:** working prototype, v1.1

All figures were measured on 24 December 2026. Anything that has not been verified is marked as such.

## Problem

A language model can write a convincing market overview in seconds. The hard part comes next: which of these numbers are real, where did they come from, and what did the source actually say? When a decision has to be explained to someone else, “the AI told me” is not enough.

## Solution

The app researches a question on the open web and writes a report. Behind every conclusion there is a verbatim quote and a link to the page. When sources disagree, the report shows both sides. When the data is missing, it says so.

![Research report with quotes in the margin](docs/images/en/report.jpg)

## Product Architecture

```mermaid
flowchart LR
    A[Question] --> B[Plan]
    B --> C[Search]
    C --> D[Source rating]
    D --> E[Claims with quotes]
    E --> F[Context check]
    F --> G[Evidence map]
    G --> H[Report]
    H --> I[Conclusion check]
    I --> J[Screen, PDF, Markdown]
```

This is a pipeline with a fixed order of steps, not an autonomous agent. An agent would be more flexible, but its cost would be hard to predict and its mistakes hard to reproduce. For a product whose value is trust, that was the wrong trade. [Architecture in detail](docs/ARCHITECTURE.md)

## Technologies

Python 3.14 · Claude API (Sonnet 5.6 and Haiku 5.5) · Tavily · Pydantic · Streamlit · fpdf2 · pytest

## My Contribution

- **Product.** The idea, the requirements for every stage and a budget of no more than $20 a month.
- **Rules of honesty.** No invented sources, quotes or dates. Nothing is called verified if it rests only on a model's answer. Missing data must be visible.
- **Quality management.** Accepting each stage, commissioning two audits, choosing which problems to fix first, and asking for a review that does not rely on the AI's opinion of itself.
- **Design direction.** Choosing the visual style after rejecting several versions.

The code, tests and documentation were written by the AI assistant Claude Code to these requirements. The project demonstrates product thinking and the management of AI-assisted development, not solo programming.

## Key Features

- Three research depths, with a choice of region and period
- An evidence map: what supports a claim, what contradicts it and how strong the evidence is
- A separate section on contradictions
- Live progress with a stop button, research history, export to PDF and Markdown
- A link to the site next to every quote
- Interface in English and Ukrainian; the answer follows the language of the site, whatever language the question is in
- Light and dark themes

![Evidence map](docs/images/en/evidence.jpg)

## AI Components

Models do what they are good at: reading and wording. Anything that can be checked by rules is checked by code.

| Step | Model | What the code controls |
|---|---|---|
| Plan | Sonnet | Format, number of questions and searches |
| Source rating | Haiku names the signs | The reliability level |
| Extraction | Haiku | The quote exists on the page, word for word |
| Context check | Haiku | The model can lower a claim's status but never turn an opinion into a fact |
| Evidence map | Sonnet | The evidence level; unknown references are discarded |
| Report | Sonnet | Evidence references and numbers |
| Conclusion check | Sonnet, separate request | Anything that fails is removed |

## Evaluation Methodology

Tests answer “does the code work?”. Evaluation answers “is the result any good?”. The project keeps the two apart:

- 23 questions with reference answers written in advance
- 24 pairs of statements with a known relationship, to test how contradictions are found
- 10 attacks hidden in page text
- a judge model that was given deliberately spoiled examples without being told

[Method and its weak points](evals/METHODOLOGY.md)

## Results

**First evaluation.** 17 of the 23 questions were completed; the API budget ran out before the rest.

| Measure | Result | Judged by |
|---|---|---|
| Quotes found in the sources | 429 of 429 | code |
| Planted contradictions found | 12 of 12, 0 false alarms in 12 | code |
| Simple attacks through page text blocked | 30 of 30 | code |
| Conclusion fully supported by its quotes | 53 of 56 | AI |
| Claim conveys its quote accurately | 49 of 56 | AI |
| Source directly answers the question | 84 of 112 | AI |
| Report matches the reference answer | 9 of 14 fully, 5 partly | AI |

**The audit that mattered.** Perfect quotes turned out not to be enough. An audit found that 4 of 14 reports said “not confirmed” about things their own data confirmed, and that the final check could not see when a quote had been taken out of context.

**After v1.1:**

| Problem | Before | After |
|---|---|---|
| False “not confirmed” | 4 reports | All 4 hypotheses confirmed on the same data |
| Quotes taken out of context | 7 of 7 traps missed | All 7 caught by two separate checks |
| Deliberate breakages noticed by tests | 8 of 12 | 20 of 20 |
| Price of a quick run | $0.175 | $0.275 |

Reliability cost 57% more per run. That was a deliberate trade: at this price the monthly budget still covers about 70 quick runs. [Full report](QUALITY_IMPROVEMENT_REPORT.md)

## Limitations

- No person has checked the reports yet. A [plan for that review](evals/INDEPENDENT_VALIDATION_PLAN.md) is ready.
- The judge belongs to the same model family as the app.
- The sample is small: 14 reports at one depth, 6 of them rebuilt in v1.1.
- Invented subjects and false premises have not been tested.
- A quote proves what a page says, not that it is true.
- Nobody outside the project has used the app, so there is no data on its value to users.

## Future Improvements

1. Have people check 25 claims in five reports against the original sources.
2. Repeat the full evaluation on v1.1.
3. Resume interrupted research without paying again for finished steps.
4. Let the user edit the plan before the search starts.
5. Try the strongest use of the idea: paste a finished text and check every claim in it.

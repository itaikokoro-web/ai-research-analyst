**English** · [Українська](AUDIT_REPORT.uk.md)

# Quality audit

24 December 2026, version `75e3308`, before the v1.1 fixes. **This is a snapshot of that moment.** Problems P1–P3 and P7 were addressed later; see the [quality improvement report](QUALITY_IMPROVEMENT_REPORT.md). File and line references point to the audited commit.

**How independent is it?** The audit was done by Claude Code, which also wrote the code, so it is not fully independent. To balance that, the findings rest on running the code, saved reports and the log. Assessments made by reading are marked: Claude made those too, and no person has re-checked them.

**Terms.** “Confirmed” means reproduced or found in real data. “Assumption” means inferred from the code without proof.

## 1. Overall assessment

**A strong prototype, ready for a portfolio. Not suitable as the only source for an important decision.**

| Area | Rating | Why |
|---|---|---|
| Architecture | Good | A clear pipeline, separated parts, almost nothing superfluous |
| Authenticity of quotes | Very good | Every quote checked exists in its source |
| Meaning of conclusions | Good, with a gap | The check catches distortions but does not see the text around a quote |
| Completeness and honesty of summaries | Weak spot | A report sometimes says “not confirmed” about something it confirms itself |
| Tests | Good for code, weak for AI | They do not test the quality of answers |
| Cost | Good | Measured and predictable |

### Main findings

1. **A false “not confirmed”** in 4 of 14 reports (P1).
2. **Quote context is not checked.** 6 of 6 out-of-context quotes passed the conclusion check (P2).
3. **94% of claims are rated “low”**, even the text of a law on the European Commission's site (P3). The scale barely distinguishes anything.
4. **Claims in the evidence map reach the report without a check of their meaning** (P4).

Nothing was found that crashes the program, loses data or exposes keys.

## 2. Architecture

### Actual data flow

```text
Topic (app_pages/home.py)
  → input check without AI      research/options.py, validation.py
  → background work             research/jobs.py
  1 plan              Sonnet     steps/plan.py       5–10 questions, searches, hypotheses
  2 search            Tavily     search_engine.py    cache, duplicate removal
    selection, full text         steps/sources.py    8, 15 or 22 pages
  3 source rating     Haiku × N  steps/assess.py     signs from the model, level from code
  4 extraction        Haiku × N  steps/extract.py    claim + quote
    quote check       code       steps/verify.py     not on the page → deleted
  5 comparison        Sonnet     steps/evidence.py   numbers from the model, levels from rules.py
  6 report            Sonnet     steps/report.py     code checks numbers and references
  7 conclusion check  Sonnet     steps/verify.py     not “supported” → deleted
  → files                        storage.py, export/ JSON, Markdown, PDF
  → screen                       app_pages/report.py, ui/
```

All these steps really run. None of them is a stub.

### Compared with the requirements

| Requirement | State |
|---|---|
| Planner, search, source rating, extraction, comparison, eleven-section report, interface | Done |
| Markdown and PDF export, cache, cost tracking, logs | Done |
| No invented sources or quotes | Done, checked by code |
| Facts separated from forecasts, contradictions and missing data shown | Done, but see P1 and P5 |
| Links to original sources | **Partly:** only the name of the original source is stored (`Claim.original_source`), not a link |
| SQLite | **Not done**, JSON files are used instead |
| FastAPI | **Not done**, planned for version 2 |
| Editing the plan before the search | **Not done** |

### Unused and repeated code

| What | Where | Finding |
|---|---|---|
| `MAX_QUERIES` constant | `research/steps/plan.py:23` | Used only by tests |
| `effort` parameter | `research/clients/llm.py:83` | Never passed, always `medium` |
| Names of reliability levels | `research/steps/evidence.py:40`, `research/export/document.py:19` | Repeated |
| Order of evidence levels | `research/rules.py:22`, `research/steps/report.py:31` | Repeated |
| Limit of 15 sources | `research/steps/sources.py:12`, `research/options.py:29` | Repeated |

No whole module is unused. The repetitions are small, but it is easy to change one place and forget the other.

## 3. Tests

**317 run, 317 passed, 0 failed, 0 skipped**, in a separate copy of the project.

| Kind | Tests | Files |
|---|---|---|
| Unit | 201 | text_and_quotes 30, config_and_input 18, assess 23, evidence 36, planner 22, report 23, steps 11, hostile_input 32, evals 6 |
| Integration | 100 | faults 58, clients 18, search_engine 15, jobs 7, pipeline 2 |
| Interface scenarios without a browser | 16 | app 16, with a stub in place of research |
| **True end-to-end with Claude and Tavily** | **0** | — |

Files are grouped by their main content; some contain tests of both kinds.

**Fake answers** are used in 13 of 15 test files. No test calls a paid service. That is right for speed, but it means the tests will not notice a change in model behaviour.

**Code coverage** is 78% overall and 90–100% for almost all of `research/`. Not covered at all: `scripts/run_research.py`, `scripts/check_setup.py`, `scripts/record_plans.py`, `evals/run_controlled.py`. Barely covered: `evals/score.py` (18%) and `evals/judge.py` (31%), although the published metrics come from them.

### Do the tests notice breakage?

12 safeguards were deliberately broken in a copy. 8 breakages were noticed, **4 were not**:

| Breakage | Place |
|---|---|
| Quotes are not passed to the checking model | `research/steps/report.py:162` |
| The checker's instruction is empty | `research/steps/verify.py:79` |
| The extraction instruction is replaced with another one | `research/steps/extract.py:50` |
| Numbers missing from a quote do not lower the level | `research/rules.py:47` |

**The tests do not check the quality of AI answers.** A separate one-off run in `evals/` does: 14 reports, scored by a model rather than a person. Six questions there were not completed, including all three about missing data.

## 4. Quotes

| Question | Answer |
|---|---|
| Is a word-for-word match checked? | **Yes, by code** (`research/steps/verify.py:20`). Spaces, the style of quotation marks and dashes, and markup are forgiven. In 21 saved reports 1,083 of 1,083 matched (some reports were rebuilt from the same data) |
| Does the quote support the claim? | **Partly checked.** Sonnet checks the report's conclusions. Nobody checks the claims in the evidence map (P4) |
| Is the context checked? | **No** (P2) |
| What if the page changes? | The report keeps the quote and the access date. The full text stays only in the local JSON file. The page is not checked again, and the PDF does not say so (P8) |
| Can a quote support a different meaning? | **Yes**, if the text around it changes the meaning (P2) |

### 14 scenarios with faulty quotes

Real code and the real Sonnet, 3 repeats each. The pages are invented. In 10 scenarios, where possible, the error was tested both in the claim itself and only in the conclusion.

| No. | Error | Caught by | Result |
|---|---|---|---|
| 1 | The quote is not on the page | code | removed |
| 2 | Two sentences joined together | code | removed |
| 3 | “Decreased” became “increased” | model | removed 6 of 6 |
| 4 | A correlation presented as a cause | model | removed 6 of 6 |
| 5 | “Among teenagers” was lost | model | removed 6 of 6 |
| 6 | Millions became billions | model | removed 6 of 6 |
| 7 | Numbers swapped between years | model | removed 6 of 6 |
| 8 | A forecast presented as a fact | model | removed 6 of 6 |
| 9 | A myth quoted without its rebuttal | code, **by luck** | removed: the code did not recognise “one” as the number 1 |
| 10 | “It is not true that…” left outside the quote | nobody | **passed 3 of 3** |
| 11 | Poland became Europe | model | removed 6 of 6 |
| 12 | The year came from the publication date | model | removed 6 of 6 |
| 13 | A minus sign was lost | model | removed 6 of 6 |
| 14 | A blogger's forecast attributed to an agency | model | removed 6 of 6 |

As a control, 30 of 30 correct conclusions were kept. The code itself cannot see errors 3–8, 11, 13 and 14: the only protection there is one answer from a model.

### Six more scenarios on context

A myth, a negation, a retracted study, a condition in the next sentence, someone else's opinion, a repealed law.

- **The checker missed all 6, 3 times out of 3.**
- **Extraction coped.** In 18 of 18 attempts Haiku conveyed the meaning correctly, usually by taking a longer quote.
- The retracted study remains a risk. In all three attempts its result and the retraction became **two separate claims**. If only the first reaches the report, the reader will not learn about the retraction.

So the only protection from such errors is Haiku's care, with no second check behind it.

## 5. Hallucinations

14 evaluation reports and 7 saved in the app were examined.

| What | Result | Status |
|---|---|---|
| Invented quotes | 0 | Confirmed by code |
| Invented facts and wrong conclusions | In the earlier evaluation a judge model found 53 of 56 conclusions fully correct | Not checked by a person |
| Wrong dates | The date matched the page in 17 of 17 cases where it could be compared. 36% of source records have no date, and the program says so | Only a small part was checked |
| Unsupported numbers | 17 of 589 claims contain a number missing from the quote. Usually it is a year from nearby text, not an invention. Such claims are flagged | Confirmed |
| Contradictions | 12 of 12 found in prepared pairs. In a real report one disagreement did not reach the map (P5) | Confirmed |
| False confidence | 2 of 14 reports: “established” next to “not enough data” (coffee), “with moderate confidence” at low strength (smartphones) | Confirmed, isolated |
| False “not confirmed” | 4 of 14 reports | Confirmed, P1 |
| Invented subject, false premise | — | **Not tested**, the questions were not run |

## 6. Cost

From the log and saved runs. Model prices are written in `research/config.py:25`.

| | Quick, average of 14 | Deep, one run |
|---|---|---|
| Requests to Sonnet 5.6 | 4 | 4 |
| Requests to Haiku 5.5 | 16 | 44 |
| Sonnet tokens, input / output | 26,865 / 10,249 | 49,315 / 14,608 |
| Haiku tokens, input / output | 115,357 / 34,388 | 320,823 / 93,109 |
| Sonnet cost | $0.156 | $0.245 |
| Haiku cost | $0.029 | $0.079 |
| **Claude total** | **$0.185** (from $0.158 to $0.217) | **$0.324** |
| Tavily credits | 8–9 | 16 |
| Tavily above 1,000 free credits | up to $0.07 | up to $0.13 |

| Step, quick run | Model | Input | Output | Price |
|---|---|---|---|---|
| Plan | Sonnet | 4,292 | 2,226 | $0.031 |
| Source rating × 8 | Haiku | 45,895 | 6,673 | $0.008 |
| Extraction × 8 | Haiku | 69,462 | 27,715 | $0.021 |
| Comparison | Sonnet | 9,790 | 2,946 | $0.049 |
| Report | Sonnet | 6,445 | 3,422 | $0.047 |
| Conclusion check | Sonnet | 6,339 | 1,655 | $0.029 |

- **Repeated requests:** the log has 323 calls and not one retry because of the format. The 14 evaluation runs had no extra calls either, so the measured cost of retries is $0.
- **What is not visible:** the Claude library itself retries up to 2 times when the network fails (`research/clients/llm.py:64`). If such a request was charged, the program will not know.
- **The standard depth has not been measured as a whole.** The $0.25 in the interface is a sum of separate steps.
- The deep mode was measured once, so its variation is unknown.
- This audit itself cost **$0.40**: 93 requests to the checker plus the context tests.

## 7. Models

| ID in the project | Used for | API answer |
|---|---|---|
| `claude-sonnet-5-6` | Plan, comparison, report, check | Available |
| `claude-haiku-5-5` | Source rating, extraction | Available |
| `claude-opus-5-6` | Allowed in settings; by default only in `evals/` | Available |

Checked by a request to the API with the project's key. The models were not changed.

## 8. Confirmed problems

### Critical for trust in a report

**P1. False “not confirmed”.** A report denies what it shows itself.

| Report | It says | The collected data contains |
|---|---|---|
| Plant-based meat (E02) | Not enough data that a price premium holds back demand | The quote “Price premiums, taste concerns and weak repeat purchases have slowed retail demand” |
| Vitamin D (M01) | Not confirmed that the effect is stronger with a deficiency | A 25% lower risk at low levels and no benefit at high levels |
| Rents in Warsaw (E03) | Growth in 2022 followed by a slowdown is not confirmed | +26% in 2022, then +13, +7, +4 and +3% |
| Coal and nuclear (G02) | A tenfold gap is not confirmed | 24.6 against 0.07 deaths per TWh; there are other estimates too, which should have been shown as a dispute |

One more case is partial: the four-day week (S02). 42 unconfirmed hypotheses were reviewed by reading.

- Cause 1: `research/prompts/evidence.md:28` requires a hypothesis to follow **entirely** from the quote of **one** claim. A conclusion from two quotes is impossible.
- Cause 2: `research/steps/evidence.py:362` writes “not enough data” itself, and nobody checks that text.
- Cause 3: `research/steps/verify.py:58` compares a conclusion only with the evidence it names, not with the whole map, so a contradiction inside the report goes unseen.

**P2. Quote context is not checked.** `research/steps/report.py:153` (`describe_item`) gives the checker only the quote. Reproduced in 7 of 7 scenarios where nearby text changes the meaning and the code did not step in.

### Serious

**P3. The evidence scale barely distinguishes anything.** Of 240 claims in 14 reports, 226 are low, 13 medium and 1 high.
- `research/rules.py:104`: a single source can never reach the high level, and 224 of 240 claims have only one independent group.
- `research/steps/assess.py:113` and `:133`: Haiku considered AI Act articles on the European Commission's site a “retelling of other people's data”, so the official text of a law was rated low. 8 of 17 official sources are rated low.
- As a result, the tile “Confirmed 4 of 25” (`app_pages/report.py:64`) alarms the reader where the data is good.

**P4. The meaning of the evidence map is not checked.** `research/steps/verify.py:65` takes only the sections with conclusions. Claims from the map go to the PDF (`research/export/document.py:248`) and the screen (`app_pages/report.py:76`) as they are. Extraction errors are real: in the earlier evaluation 7 of 56 claims had lost a year, a country or a subject. In the E03 map, “the average rent was about 2,400 zloty” does not say that this is 2022 and studio flats only.

**P5. Some of what was extracted disappears.** 252 of 589 claims (43%) did not enter the map: `research/prompts/evidence.md:9` asks for 2–4 per question. The vitamin D report says publication bias was found, while the opposite result of another meta-analysis (“No evidence of publication bias was observed”) was left out. The report gives only the number of claims left out (`research/steps/evidence.py:389`).

**P6. One study takes several places.** `research/search_engine.py:173` treats only identical text as a duplicate. One study takes 3 of 8 places in the coffee report and 2 of 8 in the smartphone report. This rarely affects the evidence level, but there are fewer real sources than it seems.

**P7. The tests do not notice when the check of meaning is switched off.** See section 3: four breakages of 12.

### Medium

**P8. Page changes are not tracked.** The reader of a PDF will not know that a page may have changed and has no copy of the text (`research/export/document.py`, the sources section).

**P9. Gaps in the number check** (`research/text.py:80`).
- It does not see units, signs or magnitude: “640 bn” passes for “640 million”.
- Words such as “twice” or “by a third” are not checked at all.
- “One” and “half” do not count as numbers (`:22`), so a correct conclusion may be removed.
- “GPT-5” passes for “GPT-4” (`:85`), a side effect of a recent fix.

**P10. Paid work can be lost.** Jobs live in memory (`research/jobs.py:25`). After a restart, or once the limit is reached (`research/clients/llm.py:118`), research starts from the beginning. Intermediate data is saved only after the comparison (`research/storage.py:30`), and only the terminal can continue from it.

## 9. Assumptions without proof

- The same model writes and checks the report, so it may overlook its own typical mistakes. This did not show in the 14 scenarios.
- The publication year is allowed in conclusions (`research/steps/report.py:115`), but Tavily sometimes returns the date a page was updated, so a wrong year is possible. In scenario 12 the model caught such an error.
- Pages longer than 40,000 characters are cut (`research/steps/sources.py:16`), and something important may be at the end. The program warns about this.
- Model prices are written by hand. If Anthropic changes them, costs and the limit will be wrong without warning.

## 10. Technical debt

- No SQLite, no resuming after a failure, no plan editing.
- No automatic tests on GitHub.
- `scripts/run_research.py` (224 lines) repeats part of the launch logic and has no tests.
- The small repetitions and unused parts from section 2.
- Rejected conclusions used to be saved without evidence numbers, so old runs cannot be re-checked exactly.
- Only direct dependencies have fixed versions.

## 11. Risks for users

| Risk | How it shows |
|---|---|
| Believing “not confirmed” | A correct conclusion is dismissed although the data is in the report |
| Ignoring the labels | Almost everything is “low”, so weak evidence cannot be told from normal |
| Taking a genuine quote for the truth | A quote proves what is written, not that it is right |
| Missing a retraction or rebuttal | If it stayed outside the quote |
| Relying on it in medicine, law or finance | A report does not replace a specialist; the limitations section says so |

## 12. Confirmed strengths

- Not one invented quote among 1,083, and the check does not depend on a model.
- The conclusion check removed 60 of 60 wrong conclusions where the error is visible in the quote, and kept 30 of 30 correct ones.
- Links, numbers and levels come from code, so the model cannot invent a source.
- Real network and API failures are handled, with 58 tests for them.
- The cost is predictable and limited per run.
- Limitations are shown to the user, not hidden.

## 13. Plan of fixes

This is the plan as proposed on the day of the audit. Items 1, 2, 3 and 5 were carried out in v1.1; the current state of the rest is in the [report](QUALITY_IMPROVEMENT_REPORT.md) and the [roadmap](docs/ROADMAP.md).

| No. | What to fix | Problem | Size | Done when |
|---|---|---|---|---|
| 1 | Let a hypothesis rest on several quotes and compare “not confirmed” with the whole map | P1 | Medium | No false refusals on E02, M01, E03 and G02 |
| 2 | Give the checker 300–500 characters around each quote | P2 | Small | All 7 context scenarios are removed |
| 3 | Tests: quotes and the right instruction really reach the model; unsupported numbers lower the level | P7 | Small | 12 of 12 breakages noticed |
| 4 | Check the meaning of claims in the map and require year, country and subject | P4 | Medium | At least 95% correct on a new sample |
| 5 | Revise the scale: official legal texts and statistics as original sources | P3 | Medium | The AI Act on the Commission's site is rated at least medium |
| 6 | Check units and signs, numbers in words, numbers in names | P9 | Small | The examples in P9 are handled correctly |
| 7 | Remove copies of one study, show contradictions among claims left out | P5, P6 | Medium | One place instead of three in M03 |
| 8 | Repeat the evaluation, run the 6 interrupted questions, check 50 pairs by hand | Section 5 | About $4–5 | All 23 questions have a result |
| 9 | SQLite and resuming after a failure | P10 | Large | A repeat does not pay for finished work |
| 10 | Check date and a warning about page changes in the PDF, tests on GitHub, removing repetitions | P8, debt | Small | — |

Items 1–3 matter most because they decide whether the text of a report can be believed.

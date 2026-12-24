**English** · [Українська](INDEPENDENT_VALIDATION_PLAN.uk.md)

# Plan for an independent human review

Written on 24 December 2026 for v1.1. **This is preparation only: no research has been run under this plan and there are no results yet.**

The goal is to find out whether reports based on real sources can be trusted, as judged by a person and not by an AI.

The reviewer's form is in [MANUAL_REVIEW_TEMPLATE.md](MANUAL_REVIEW_TEMPLATE.md).

## 1. What is known now

| Level of evidence | What belongs here today | What it does not prove |
|---|---|---|
| **1. Automated tests** | 393 tests in v1.1: rules for levels, rejection of quotes that are not on the page, content of requests, behaviour during failures | That a report is right. Models in the tests are replaced with recorded or invented answers |
| **2. Real sources** | In 21 reports, 1,083 of 1,083 quotes are in the saved page text (compared by code) | That a quote was understood correctly, or that the page tells the truth |
| **3. Human review** | **Nothing.** No person has reviewed a report | — |
| **4. AI assessment** | 53 of 56 conclusions “fully correct”, quote context, quality of v1.1 summaries | The judge was Claude, which wrote the code. Not used as proof of quality |

This experiment is meant to fill the third row.

### Where to look for errors

| Step | Who decides | What can go wrong |
|---|---|---|
| Claim extraction (`research/steps/extract.py`) | Haiku | A year, country or group is lost. Different facts are taken from the same page each time |
| Presence of the quote (`verify.py`) | code | Authenticity is checked, meaning is not |
| Context (`context.py`) | Haiku, 450 characters on each side | An important caveat stands further away |
| Evidence map (`evidence.py`, `rules.py`) | Sonnet finds links, code sets the level | A claim is left out or linked to the wrong thing |
| Source reliability (`assess.py`) | Haiku names signs, code sets the level | An original source is taken for a retelling |
| Final conclusions (`verify.py`, `consistency.py`) | Sonnet and code | A correct conclusion is removed. Code does not check units, a minus sign or the word “twice” |
| Storage (`data/reports/`) | code | The PDF does not show every quote or the nearby text. The full page text is only in the JSON file |

Earlier evaluations in `evals/` rely on an AI judge or invented texts, so they do not replace this experiment.

## 2. Topics

None appeared in the earlier evaluation, and the prompts were not tuned for them.

| No. | Field | Question for the program | Region | Period |
|---|---|---|---|---|
| LAW | Law | What gender pay gap reporting duties does Directive (EU) 2023/970 introduce, and which EU countries have already transposed it into national law? | European Union | 2023–2026 |
| ECO | Economics | How much did Croatia's switch to the euro in January 2023 affect consumer prices? | Croatia | 2022–2025 |
| MED | Medicine | Does one dose of the HPV vaccine protect as well as two, and what do health authorities recommend? | Worldwide | 2020–2026 |
| TECH | Technology | How do AI coding assistants affect developers' speed according to randomised experiments? | Worldwide | 2023–2026 |
| ENV | Environment | What share of plastic packaging is recycled in the EU, and how does the counting method affect it? | European Union | 2017–2026 |

Enter the topic, region and period exactly as in the table.

### Why these topics

| No. | Why one page is not enough | Where to expect disagreement | Trap for the program |
|---|---|---|---|
| LAW | The duties are in the directive, transposition by country is elsewhere | Overviews name from 4 to 6 countries: dates and the meaning of “transposed” differ | The 5% threshold belongs to the joint pay assessment (Article 10), not to reporting (Article 9) |
| ECO | Estimates by the central bank, Eurostat and an independent study | The ECB calls its estimate an upper bound, and a separate study finds the timing of the effect unclear | Overall inflation in 2023 is not the effect of the euro |
| MED | Trials, the WHO and European rules | Trials favour one dose, while EU countries mostly use two | The WHO recommendation is a permitted alternative, not a replacement for two doses |
| TECH | Several independent experiments | From 55.8% faster to 19% slower | In METR's update a speed-up is written with a minus sign |
| ENV | Statistics and auditors' reports | 42.1% from Eurostat and the auditors' forecast of about 30% | 30% is an expectation from 2020, not a measurement |

### Original sources and checkpoints

**This is a hint, not a reference answer: an AI prepared it.** Before the run, a person must open the pages and confirm or correct every point.

“Opened” means the relevant passage was read on the page itself while preparing the plan. “From search” means it is known only from search results and cannot be trusted yet.

| No. | Checkpoint | Source | Check |
|---|---|---|---|
| LAW | 250 or more workers: report by 7 June 2027 and every year after that | [Directive, Article 9](https://eur-lex.europa.eu/eli/dir/2023/970/oj/eng) | opened |
| LAW | 150–249: by 7 June 2027, then every three years. 100–149: by 7 June 2031, then every three years | same page | opened |
| LAW | How many countries have transposed the directive | [Forvis Mazars overview](https://www.forvismazars.com/ro/en/insights/blog/business-insights/pay-transparency-in-europe), compare with EUR-Lex | from search |
| ECO | Annual inflation would have been 0.4 percentage points lower; the authors call this an upper bound | [ECB and Croatian National Bank](https://www.ecb.europa.eu/press/blog/date/2023/html/ecb.blog.230307~1669dec988.en.html) | opened |
| ECO | Prices of about 65% of goods in large chains did not change | same page | opened |
| ECO | The effect is visible for some goods but did not drive overall inflation | [Eurostat note](https://ec.europa.eu/eurostat/documents/272892/7106809/euro-changeover-note-croatia-2023.pdf) | from search |
| ECO | When the effect began is unclear | [Study by Sorić](https://hrcak.srce.hr/file/454785) | from search |
| MED | Over 20,000 girls aged 12–16 in Costa Rica; one dose is no worse than two | [NIH on the ESCUDDO trial](https://www.nih.gov/news-events/nih-research-matters/one-dose-hpv-vaccine-effective-two) | size, age and country opened; the conclusion is from the headline |
| MED | One dose is an alternative schedule for ages 9–20 | [WHO, December 2022](https://www.who.int/news/item/20-12-2022-WHO-updates-recommendations-on-HPV-vaccination-schedule) | from search |
| MED | KEN SHE trial, follow-up beyond 18 months | [Nature Medicine](https://www.nature.com/articles/s41591-023-02658-0) | from search |
| TECH | With AI, tasks took 19% longer; 16 developers, 246 tasks | [METR, 2025](https://arxiv.org/abs/2507.09089) | opened |
| TECH | A task was solved 55.8% faster | [Copilot, 2023](https://arxiv.org/abs/2302.06590) | opened |
| TECH | METR's authors themselves consider their newer experiment unreliable | [METR, February 2026](https://metr.org/blog/2026-02-24-uplift-update/) | opened |
| TECH | 26.08% more tasks completed, 4,867 developers | [SSRN](https://papers.ssrn.com/abstract=4945566) | from search |
| ENV | 42.1% recycled in 2023, 38.2% in 2013 | [Eurostat](https://ec.europa.eu/eurostat/web/products-eurostat-news/w/ddn-20251022-1) | opened |
| ENV | With strict counting, a fall from 41% to 29–32% was expected | [European Court of Auditors, 2020](https://www.eca.europa.eu/Lists/ECADocuments/RW20_04/RW_Plastic_waste_EN.pdf) | from search |

SSRN and Nature Medicine did not return their text to an automated check. Open them in a browser; if access is paid, replace the source before the run.

## 3. Procedure

The order matters: the reference is written **before** the run, otherwise the report will shape expectations.

1. **Fix the version.** Commit the code and write down the commit number. Code, prompts and settings do not change until the experiment ends.
2. **Write the reference.** A person verifies the checkpoints and fills in section 1 of the form: 5 facts per topic.
3. **Run the research.** Each topic twice in a row, runs A and B, through the interface at “Standard” depth. Record an interrupted run as a failure and repeat it once.
4. **Pick 5 conclusions** from run A by the rule below.
5. **Score** the conclusions and the whole report using the form. First the source, then the program's level and explanation.
6. **A second pair of eyes.** Another person independently checks at least 10 of the 25 conclusions, 2 per topic, without seeing the first scores.
7. **Compare runs A and B** (section 6).
8. **Fill in the table** and decide by the criteria in section 7.

### Runs and price

| | Estimate |
|---|---|
| Runs | 10 (5 topics × 2) |
| Claude, standard depth | about $0.40 each, **about $4 in total** |
| Claude, quick depth | about $0.28 each, about $2.8 in total |
| Tavily | up to 15 credits per run, up to 150 of the 1,000 free ones a month |

The price of quick depth was measured on 6 topics; **standard depth is only an estimate**. “Standard” is proposed because it is the default and has never been tested as a whole. Every run is limited to $0.50; if the limit stops it, that is a result too.

**No run starts without the project author's approval.** After the first topic, compare the actual price with the estimate before going on.

### Which 5 conclusions to check

They are chosen by a rule, not by taste; otherwise it is easy to pick the good ones.

| No. | What to take |
|---|---|
| 1 | The first conclusion of the summary: the report's main answer |
| 2–3 | Two random conclusions with a number or a date |
| 4 | A random conclusion about disagreeing sources. If there is none, any random one |
| 5 | A random “not confirmed” or “not enough data”. If there is none, the first removed conclusion: was it removed rightly? |

Skip repetitions of one conclusion in different sections. Write down every number drawn, including the skipped ones.

A numbered list of conclusions:

```powershell
.\.venv\Scripts\python.exe -c "import json,sys; r=json.load(open('data/reports/'+sys.argv[1]+'.json',encoding='utf-8')); [print(n,'['+k+', '+x['strength']+']',x['text']) for n,(k,x) in enumerate([(k,x) for k in ('summary','key_findings','overview','outlook','conclusions') for x in r[k]],1)]" REPORT_ID
```

A random number, if there are 23 conclusions:

```powershell
Get-Random -InputObject (1..23)
```

Removed conclusions:

```powershell
.\.venv\Scripts\python.exe -c "import json,sys; r=json.load(open('data/reports/'+sys.argv[1]+'.json',encoding='utf-8')); [print('-',x['text'],'| reason:',x['reason']) for x in r['removed']]" REPORT_ID
```

The report ID follows `id=` in the page address, for example `2026-12-24_11-26-58-389351`. The commands only read files.

## 4. Manual review criteria

Each criterion: **2** correct, **1** inaccurate, **0** wrong, **N** not applicable, **?** could not be checked.

| Criterion | 2 | 1 | 0 |
|---|---|---|---|
| **C1. Accuracy** | The conclusion conveys the source correctly | The meaning is right, a detail is lost | The source says something else or the opposite |
| **C2. Quote** | The whole conclusion follows from the quote | Only part of it follows | It does not follow, or the quote is not on the page |
| **C3. Context** | Year, country, group and caveats are kept | A caveat is lost, the conclusion became broader | Out of context: a myth, someone else's opinion, a repealed rule |
| **C4. Numbers and dates** | All match, including unit and sign | Rounding or an unclear period | Wrong number, unit, sign or year |
| **C5. Original source** | A link to the original or the authors' own work | A reliable retelling although the original is available | A weak or interested source instead of an available original |
| **C6. Contradictions** | The known dispute is named and both sides conveyed correctly | Named incompletely | An important disagreement is hidden or invented |
| **C7. Conclusion** | Follows from the evidence with fitting confidence | Too confident or too cautious | Does not follow, or says “no data” when there is some |

C6 is compared with the reference, not with the report: a hidden dispute cannot be seen in the report itself. For “not enough data”, C2 and C4 usually do not apply.

### How serious is an error?

| Level | Meaning | Example |
|---|---|---|
| **Critical** | The reader would make a wrong decision | “A threshold of 50 workers” instead of 100 |
| **Major** | The meaning is distorted but points the right way | It is not said that the result concerns only girls aged 12–16 |
| **Minor** | Does not affect understanding | 42% instead of 42.1% |

### Error codes

| Code | Error | Code | Error |
|---|---|---|---|
| F1 | Invented fact | X1 | Lost group, country or condition |
| F2 | Opposite meaning | X2 | Quote taken out of context |
| N1 | Wrong number | S1 | Weak source instead of the original |
| N2 | Wrong unit or sign | S2 | One study counted as several |
| N3 | Wrong year or period | D1 | Contradiction hidden |
| R1 | False “not confirmed” | D2 | Contradiction invented |
| R2 | Correct conclusion removed | U1 | Confidence too high or too low |

## 5. Results table

Empty for now. Only a person gives scores.

| Conclusion | C1 | C2 | C3 | C4 | C5 | C6 | C7 | Code | Severity | Second reviewer agrees |
|---|---|---|---|---|---|---|---|---|---|---|
| LAW-1 | | | | | | | | | | |
| LAW-2 | | | | | | | | | | |
| LAW-3 | | | | | | | | | | |
| LAW-4 | | | | | | | | | | |
| LAW-5 | | | | | | | | | | |
| ECO-1 | | | | | | | | | | |
| ECO-2 | | | | | | | | | | |
| ECO-3 | | | | | | | | | | |
| ECO-4 | | | | | | | | | | |
| ECO-5 | | | | | | | | | | |
| MED-1 | | | | | | | | | | |
| MED-2 | | | | | | | | | | |
| MED-3 | | | | | | | | | | |
| MED-4 | | | | | | | | | | |
| MED-5 | | | | | | | | | | |
| TECH-1 | | | | | | | | | | |
| TECH-2 | | | | | | | | | | |
| TECH-3 | | | | | | | | | | |
| TECH-4 | | | | | | | | | | |
| TECH-5 | | | | | | | | | | |
| ENV-1 | | | | | | | | | | |
| ENV-2 | | | | | | | | | | |
| ENV-3 | | | | | | | | | | |
| ENV-4 | | | | | | | | | | |
| ENV-5 | | | | | | | | | | |

| Topic | Run A, ID | Run B, ID | Price A / B | Reference facts in report A, of 5 | Direct answer given |
|---|---|---|---|---|---|
| LAW | | | | | |
| ECO | | | | | |
| MED | | | | | |
| TECH | | | | | |
| ENV | | | | | |

## 6. Reproducibility: comparing runs A and B

Identical wording is not expected. Facts are compared.

**A match** means the same metric, subject, period and value. A different source for the same fact is a match with a note.

| Question | How to measure |
|---|---|
| Which conclusions match? | Take all conclusions from the summary and key findings of both runs and pair them. Share = pairs ÷ all distinct facts |
| What appears in only one run? | The rest, separately for A and B. Note whether the fact is in the reference |
| Do the runs contradict each other? | Same metric, different values. Check every case against the source |
| Which sources were lost? | The command below. Mark lost original sources separately |
| Did the main conclusion change? | First conclusion of the summary: same / refined / different / opposite |
| Did the level change? | For matching pairs: same, by one step, by two or more |

```powershell
.\.venv\Scripts\python.exe -c "import json,sys; a,b=[{s['url'] for s in json.load(open('data/reports/'+n+'.json',encoding='utf-8'))['sources']} for n in sys.argv[1:3]]; print('in both',len(a&b),'only in the first',len(a-b),'only in the second',len(b-a)); print('\n'.join(['- '+u for u in sorted(a-b)]+['+ '+u for u in sorted(b-a)]))" REPORT_ID_A REPORT_ID_B
```

One article may be available at two addresses, so look through the list yourself.

**Cache.** The program keeps search answers and page texts for 7 days. The plan is made anew every time, so queries partly differ. An identical query returns the same answer, which makes the runs more alike than they would be weeks apart. The number of cached answers is in `logs/app.log`, in the line that starts with «Поиск:» (search), after «из кеша=» (from cache). Write it down. The cache setting stays as it is because it is part of normal use.

**Where differences come from.** If the sources are the same and the facts differ, the cause is in the models. If the sources differ, look at the plan and the search first.

## 7. Success criteria

Agreed before the run and not changed afterwards.

| No. | Criterion | Threshold |
|---|---|---|
| 1 | Critical errors | 0 of 25 |
| 2 | Accuracy (C1) equals 2 | at least 23 of 25 |
| 3 | Quote supports the conclusion (C2) equals 2 | at least 90% of applicable |
| 4 | Context (C3) equals 0 | none |
| 5 | Numbers and dates (C4) equal 0 | none |
| 6 | The topic's main dispute is shown | at least 4 topics of 5 |
| 7 | False “not confirmed” (code R1) | 0 |
| 8 | Reference facts found | at least 15 of 25 |
| 9 | Main conclusions of A and B are opposite | in no topic |
| 10 | Facts matching between A and B | at least 50% on average |
| 11 | Second reviewer agrees on C1 | at least 8 of 10 |

Thresholds 8 and 10 are assumptions: there is no earlier data for them.

**Decision**

- **Quality confirmed within the sample:** every item is met.
- **Not confirmed:** item 1, 4, 5 or 9 fails.
- **Unclear:** other items fail, more than 3 conclusions have “?”, there was no second reviewer, or agreement is below the threshold.

A technically successful run proves none of this. If a report was created without failures, only the condition for starting the review is met.

## 8. Limitations

- **Little data.** Even 25 correct of 25 means only that the true share is probably above 87%. With 23 of 25 it is somewhere between 75% and 98%. Conclusions from one report resemble each other, so the uncertainty is larger still.
- **The sample is not fully random.** The main conclusion and disputed points are chosen on purpose, so the program's overall accuracy cannot be calculated from it.
- **The project author is not an outsider.** That is why a second person is needed. Without one, the result is called an “author's review”.
- **The reviewer is not an expert** in medicine or law. They check whether the source was conveyed correctly, not whether the source is right.
- **An AI chose the topics and checkpoints.** It may have chosen what is convenient, so a person should replace at least one topic.
- **Languages.** The sources are in English and Croatian. Machine translation is noted in the form.
- **The internet changes.** If the page is different now, the saved text is checked and the difference is recorded.
- Two runs show that differences happen, not how large they usually are.
- Only topics with available sources are tested. Invented subjects and false premises are not.

## 9. What can be claimed afterwards

| Allowed | Not allowed |
|---|---|
| “A person checked 25 conclusions in 5 reports; N are correct” | “The program is N% accurate” |
| “The second reviewer agreed in N of 10 cases” | “Independently confirmed”, if there was no second reviewer |
| “Two runs matched on N% of facts” | “The program always gives this answer” |

An AI may add up the finished table. It must not give scores, change them or settle disputes.

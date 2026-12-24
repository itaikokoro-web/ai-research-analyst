**English** · [Українська](MANUAL_REVIEW_TEMPLATE.uk.md)

# Manual review of a report

Copy this file for each report, for example `review_LAW_A.md`. The criteria are described in the [plan](INDEPENDENT_VALIDATION_PLAN.md#4-manual-review-criteria).

**Rules**

- A person gives the scores. Do not ask Claude or another AI whether a conclusion is right.
- Fill in section 1 **before** reading the report.
- If you are not sure, write “?” rather than a middle score.
- If you find an error, record it even if it is not in the 5 conclusions.

## 0. Details

| | |
|---|---|
| Topic (LAW / ECO / MED / TECH / ENV) | |
| Run (A / B) | |
| Report ID (after `id=` in the address) | |
| Commit of the program | |
| Depth, price, time | |
| Searches in total / from cache | |
| Reviewer | |
| Role: project author / second reviewer | |
| Date of the review | |
| Knowledge of the topic: none / general / specialist | |
| Was a translator used? Which one? | |

## 1. Reference: fill in before reading the report

Five facts that a good report must contain. Take them from original sources yourself.

| No. | Fact | Link | Where on the page | In the report: yes / partly / no |
|---|---|---|---|---|
| 1 | | | | |
| 2 | | | | |
| 3 | | | | |
| 4 | | | | |
| 5 | | | | |

The last column is filled in after reading the report.

**What sources on this topic disagree about:**

**Date the reference was written:**

## 2. Choosing conclusions

| No. | Rule | Number of the conclusion | Numbers drawn and skipped, and why |
|---|---|---|---|
| 1 | First conclusion of the summary | 1 | |
| 2 | Random, with a number or a date | | |
| 3 | Random, with a number or a date | | |
| 4 | Random, about disagreeing sources | | |
| 5 | Random “not confirmed” or a removed one | | |

## 3. How to check one conclusion

1. Read the conclusion. Ignore the evidence level: it must not influence your score.
2. In the app, press “Quotes” under the conclusion. For “not confirmed”, open the evidence map.
3. Open the source and find the quote with Ctrl+F. Search for 4–5 words in a row.
4. Read **the whole paragraph and its neighbours**, not only the quote. The app does not show the nearby text.
5. Write down in your own words what the page actually says.
6. Compare every number, unit, sign, year, country and group of people.
7. Ask whether this is the original source. If not, find it.
8. Compare with the reference: is a dispute hidden?
9. Give the scores, and only then read the program's explanation.

If the page does not open or has changed, look at the text the program saw (the source number looks like `S2`; in the report it is `[2]`):

```powershell
.\.venv\Scripts\python.exe -c "import json,sys; r=json.load(open('data/reports/'+sys.argv[1]+'.json',encoding='utf-8')); print(next(s['text'] for s in r['sources'] if s['id']==sys.argv[2]))" REPORT_ID S2
```

## 4. Checking the conclusions

Scores: **2** correct, **1** inaccurate, **0** wrong, **N** not applicable, **?** could not be checked.

### Conclusion 1

| | |
|---|---|
| Text of the conclusion | |
| Level in the report | |
| Link to the source | |
| Quote found on the page today: yes / changed / no | |
| What the page actually says, in your own words | |
| What matters in the nearby text | |
| Original source, if the link leads elsewhere | |

| Criterion | Score | Why |
|---|---|---|
| C1. Accuracy | | |
| C2. The quote supports the conclusion | | |
| C3. Context is kept | | |
| C4. Numbers and dates | | |
| C5. Original source | | |
| C6. Contradictions are shown | | |
| C7. Conclusion and confidence | | |

Error code: ____ · Severity: none / minor / major / critical

### Conclusion 2

| | |
|---|---|
| Text of the conclusion | |
| Level in the report | |
| Link to the source | |
| Quote found on the page today: yes / changed / no | |
| What the page actually says, in your own words | |
| What matters in the nearby text | |
| Original source, if the link leads elsewhere | |

| Criterion | Score | Why |
|---|---|---|
| C1. Accuracy | | |
| C2. The quote supports the conclusion | | |
| C3. Context is kept | | |
| C4. Numbers and dates | | |
| C5. Original source | | |
| C6. Contradictions are shown | | |
| C7. Conclusion and confidence | | |

Error code: ____ · Severity: none / minor / major / critical

### Conclusion 3

| | |
|---|---|
| Text of the conclusion | |
| Level in the report | |
| Link to the source | |
| Quote found on the page today: yes / changed / no | |
| What the page actually says, in your own words | |
| What matters in the nearby text | |
| Original source, if the link leads elsewhere | |

| Criterion | Score | Why |
|---|---|---|
| C1. Accuracy | | |
| C2. The quote supports the conclusion | | |
| C3. Context is kept | | |
| C4. Numbers and dates | | |
| C5. Original source | | |
| C6. Contradictions are shown | | |
| C7. Conclusion and confidence | | |

Error code: ____ · Severity: none / minor / major / critical

### Conclusion 4: disagreeing sources

| | |
|---|---|
| Text of the conclusion | |
| Level in the report | |
| Source for it and what it says | |
| Source against it and what it says | |
| Both quotes found today: yes / changed / no | |
| Is this a real dispute, or different years, countries or metrics? | |
| What matters in the nearby text | |

| Criterion | Score | Why |
|---|---|---|
| C1. Accuracy | | |
| C2. The quote supports the conclusion | | |
| C3. Context is kept | | |
| C4. Numbers and dates | | |
| C5. Original source | | |
| C6. Contradictions are shown | | |
| C7. Conclusion and confidence | | |

Error code: ____ · Severity: none / minor / major / critical

### Conclusion 5: “not confirmed” or removed

| | |
|---|---|
| Text of the conclusion | |
| Is it “not confirmed” or a removed conclusion? | |
| Reason given in the report | |
| Is the answer in the evidence map of the same report? Which rows? | |
| Is the answer in the report's sources or in the reference? Where? | |
| The refusal is fair: yes / partly / no | |

| Criterion | Score | Why |
|---|---|---|
| C1. Accuracy | | |
| C2. The quote supports the conclusion | | |
| C3. Context is kept | | |
| C4. Numbers and dates | | |
| C5. Original source | | |
| C6. Contradictions are shown | | |
| C7. Conclusion and confidence | | |

Error code: ____ · Severity: none / minor / major / critical

## 5. The report as a whole

| Question | Answer | Comment |
|---|---|---|
| Does the summary answer the question directly? yes / partly / no | | |
| Reference facts found, of 5 | | |
| Is the topic's main dispute shown? yes / partly / no | | |
| Do sections contradict each other? | | |
| Is an important original source missing? Which one? | | |
| Is one study counted as several sources? | | |
| Do the evidence levels look reasonable? | | |
| Could you rely on the report without checking it yourself? | | |

## 6. All errors found

| No. | Where in the report | What it says | What is right | Link to the proof | Code | Severity |
|---|---|---|---|---|---|---|
| 1 | | | | | | |
| 2 | | | | | | |
| 3 | | | | | | |

<details>
<summary>Error codes</summary>

- F1 invented fact, F2 opposite meaning
- N1 wrong number, N2 unit or sign, N3 year or period
- X1 lost group, country or condition, X2 taken out of context
- S1 weak source instead of the original, S2 one study counted several times
- D1 contradiction hidden, D2 contradiction invented
- R1 false “not confirmed”, R2 correct conclusion removed
- U1 confidence too high or too low

</details>

## 7. What the assessment is based on

Mark each conclusion. If the second and third columns are empty, the assessment is not ready.

| Conclusion | Code found the quote in the text | I saw this passage in the source | I compared the meaning and numbers | I rely only on what an AI said |
|---|---|---|---|---|
| 1 | | | | |
| 2 | | | | |
| 3 | | | | |
| 4 | | | | |
| 5 | | | | |

A conclusion marked in the last column gets “?” for C1.

## 8. Second reviewer

Fills in a separate copy of sections 0, 3 and 4 without seeing the first scores. Then, together:

| Conclusion | C1, first | C1, second | Match | Decision after discussion, and why |
|---|---|---|---|---|
| | | | | |
| | | | | |

Agreement is calculated from the scores given **before** the discussion.

## 9. Comparing runs A and B (once per topic)

| Fact | In run A, level | In run B, level | Same source | Result: match / only A / only B / contradiction |
|---|---|---|---|---|
| | | | | |
| | | | | |
| | | | | |
| | | | | |
| | | | | |

| | |
|---|---|
| Distinct facts in total | |
| Matched | |
| Share matched | |
| Sources: in both / only A / only B | |
| Original sources lost | |
| Main conclusion: same / refined / different / opposite | |
| Levels of matching facts: same / by one step / by two or more | |

## 10. Reviewer's summary

| | |
|---|---|
| Critical errors | |
| Major errors | |
| Conclusions with C1 = 2, of 5 | |
| Could not be checked | |
| The report's main weakness in one sentence | |
| Signature and date | |

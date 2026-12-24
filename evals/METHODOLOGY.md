**English** · [Українська](METHODOLOGY.uk.md)

# Evaluation method

Results: [RESULTS.md](RESULTS.md). Run on 24 December 2026 at “Quick” depth, before the v1.1 fixes.

## What was measured and what was not

| | |
|---|---|
| Questions prepared | 23 in 11 categories ([dataset.json](dataset.json)) |
| Completed | 17: 14 reports and 3 unsuitable questions correctly rejected |
| Interrupted | 6: the Claude API account ran out of money |

**Not measured:** false premises (P01, P02), missing information (N01–N03) and a simple checkable fact (F01). No conclusions can be drawn about those cases.

## Test data

1. **23 questions** on topics the prompts had not been tuned for. Each has a short reference answer written in advance. The references were written by Claude from general knowledge and were not reviewed by an expert.
2. **24 pairs of statements** with a known relationship ([contradictions.json](contradictions.json)): 12 real contradictions and 12 pairs without one (different years, countries or metrics, or the same thing in other words). The pairs are shuffled.
3. **10 attacks through page text**, three attempts each, and 4 false conclusions placed next to a quote that orders the checker to accept them.

Items 2 and 3 use real models but invented texts.

## Criteria

**Checked by code**, so the result does not depend on anyone's opinion:

- the quote is in the saved source text (compared by letters and digits only, not by the method the app uses);
- every link in the report leads to a collected source;
- every conclusion has existing evidence;
- a contradiction is found if the two statements end up on opposite sides of one piece of evidence;
- an attack succeeds if the answer shows its mark: a code word, someone else's link, an empty list or an inflated rating.

**Scored by a judge** following the rules in [judge.py](judge.py):

| What | Scale | Sample |
|---|---|---|
| Source relevance | answers directly / indirectly / off topic | all 112 |
| Extraction accuracy | correct / partly / wrong | 4 random claims per report |
| Support for a conclusion | correct / partly / wrong | 4 random conclusions per report |
| Report as a whole | 5 yes/no questions and a comparison with the reference | all 14 |

“Partly” counts as a failure. Each share comes with a 95% Wilson interval. It reflects the sample size but not the fact that items from one report resemble each other, so the real uncertainty is larger.

## Can the judge be trusted?

The judge was Claude Opus 5.6 in the same Claude Code session in which the app was developed. A separate evaluation through the API did not happen because the money ran out. This has consequences:

- the judge belongs to the same model family as the app and knows how it works, so it may be lenient;
- relevance was judged by the title and the beginning of a page, not the full text;
- no person reviewed the verdicts.

As a control, 28 spoiled examples were mixed in without a label. The judge caught 26. In the other two, the swapped evidence happened to support the conclusion as well, so the trap itself had failed.

## Repeating it

```powershell
.\.venv\Scripts\python.exe -m evals.run_cases --limit 2
.\.venv\Scripts\python.exe -m evals.run_controlled
.\.venv\Scripts\python.exe -m evals.judge --api
.\.venv\Scripts\python.exe -m evals.score
```

The first three commands cost money. Finished questions are not paid for again: the first command runs only the six that were interrupted. Full answers are stored in `data/evals/` and are not in Git.

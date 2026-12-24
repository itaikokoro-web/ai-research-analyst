**English** · [Українська](QUALITY_IMPROVEMENT_REPORT.uk.md)

# Quality Improvement v1.1

24 December 2026. Starting point: commit `75e3308`. The work answers the problems found in the [quality audit](AUDIT_REPORT.md); the labels P1, P2 and so on come from there.

## In short

| Problem | Before | After |
|---|---|---|
| P1. False “not confirmed” | 4 reports | All 4 hypotheses confirmed on the same data |
| P2. Quote context | 7 of 7 traps missed | All 7 caught, by each of two checks separately |
| P3. Evidence strength | AI Act report: 0 of 21 rated high | 12 of 21 rated high |
| Tests | 317, noticed 8 of 12 breakages | 393 plus 1 paid, notice 20 of 20 |
| Price of a quick run | $0.175 | **≈ $0.275, 57% more** |

Both prices were measured on the same six topics and the same pages.

## What changed in the program

The order of steps is the same. Two checks were added.

1. **Quote context** (`research/steps/context.py`, Haiku). The model sees the quote, up to 450 characters on each side, the claim, its type, and the source's address, date, author and reliability. Anything taken out of context is dropped. If a caveat was lost, such as a year or a group of people, it is attached to the claim.
2. **A second look** (`recheck_unconfirmed` in `research/steps/evidence.py`, Sonnet). Before writing “not enough data”, the program goes through every collected claim, including those left out of the evidence map.

In addition:

- **Several quotes together.** “Ten times higher” may follow from two numbers. The weakest quote sets the level of such a conclusion.
- **“No data”, “partly confirmed” and “sources say the opposite”** are now three different answers.
- **Consistency of the report** (`research/steps/consistency.py` and `verify.py`). Code and the checking model look for “no data” conclusions that contradict what was collected. These are removed and recorded in `consistency_issues`.
- **The conclusion check** now receives 300 characters of context, source details and the whole evidence map.
- **Two concepts instead of one** (`research/rules.py`). The reliability of a source and the weight of a claim are calculated separately, and the explanation states the reason. The official text of a law is sufficient on its own, but only for what the document says, not for its effects. A retelling does not replace the original. The type of site alone decides nothing.
- **The number check** no longer removes a conclusion because of a year, a sample size or “type 2 diabetes” if these have already been matched with the page.

## Fixes and their evidence

### P1. The four reports from the audit

The same claims as before, real models, new code:

| Report | Hypothesis | Before | After | Based on |
|---|---|---|---|---|
| E02 | A price premium holds back demand | no data | confirmed | a direct quote |
| M01 | The effect is stronger with vitamin D deficiency | no data | confirmed | two quotes together |
| E03 | Growth in 2022, then a slowdown | no data | confirmed | five quotes together |
| G02 | Coal is at least 10 times deadlier than nuclear | no data | confirmed | several estimates together |

All four are rated “low” because the sources themselves are weak. That is correct: the false refusal was fixed, not the confidence inflated.

The reports were then rebuilt in full, including a new extraction:

- **E02, M01, G02:** no false refusals, and the summary now answers the question directly.
- **E03:** “partly confirmed”. This time the extraction model did not pick up the year-by-year series, so there was nothing to confirm the whole hypothesis with. No false “no data” remains.

The consistency check also found an error the audit had missed. The AI Act report said it was unknown whether every company had joined the Code of Practice, although its own data named Meta's refusal. That conclusion was removed.

### P2. Context

17 cases: 11 faulty (7 from the audit and 4 new) and 6 honest.

| Check | Faulty | Honest |
|---|---|---|
| First, Haiku, 3 repeats each | 33 of 33 caught | 18 of 18 kept |
| Second, Sonnet, if the first stays silent, 1 repeat | 11 of 11 removed | 6 of 6 kept |

### P3. Evidence strength

In the AI Act report, 12 claims about the content of the law are now rated high, with the explanation that the content of an official document was taken from the document itself. Levels in the other five reports barely changed, because their sources really are weak.

## Test results

| Set | Result |
|---|---|
| The previous 317 tests | 317 passed, none was changed |
| New, `tests/test_quality.py` | 76 passed |
| Paid, `tests/test_live.py` | Run once, passed; normally skipped |

The new tests do not simply repeat their own answers:

- The 4 false refusals and the 17 context cases run **recorded answers from real models** through the code (`tests/fixtures/recorded/`).
- The request body is intercepted inside the real Anthropic library. This proves that the instruction, quote, context, address and the whole map are actually sent.
- 20 safeguards were deliberately broken in a copy. The tests noticed all 20, including the 4 that the audit showed were missed.

Along the way an old test caught a mistake in the new code, and a new test caught another. Both were fixed in the code.

*The translation of the project into English and Ukrainian came later and added its own tests. The numbers here describe v1.1 as it was accepted.*

## What is confirmed and what still rests on AI

**Confirmed by code and tests:** the levels and rules, the link between every conclusion and its quotes, the content of requests, the rejection of invented numbers, compatibility with older reports, price and time.

**Based on answers or reading by an AI, not checked by a person:**

- whether the models decide correctly in real reports, not only in prepared cases;
- that the new summaries are better than the old ones: they were read by Claude, which also wrote the code;
- the expected answers for the 17 context cases: these were also written by Claude.

## What remains

| Problem | Details |
|---|---|
| **The conclusion check became stricter** | In the semaglutide report it removed the main conclusion (14.9%) because it did not mention some of the participants. The summary kept the shares of people who lost weight but not the average |
| Extraction varies | Slightly different claims are taken from the same page each time. The full E03 report depends on this |
| The site with the AI Act text | Haiku still considers it a retelling. The high ratings came from other European Commission pages |
| The scale outside law | On topics with weak sources almost everything stays “low” |
| One study on several sites (P6) | Outside the scope of this stage |
| Units, signs and words such as “twice” (part of P9) | Code does not see them; only the model guards against such errors |
| Missing data, false premises | Still untested |

## Cost

Average over six topics (E02, M01, E03, G02, L01, M02):

| | Before | After |
|---|---|---|
| Requests to Claude | 20 | 28 |
| Claude, quick run | $0.175 | $0.275 |
| Time without the plan | 103 s | 123 s |

The plan was not made again; its earlier price of $0.031 is included in both columns.

| Where the increase goes | About |
|---|---|
| Conclusion check with context | $0.04 |
| Second look | $0.03 |
| Report and comparison | $0.02 |
| Context check (Haiku) | $0.01 |

**A deep run has not been measured.** Calculated from token counts, it should cost about $0.52 instead of $0.32. That is above the default limit `MAX_COST_USD=0.50`. The limit is checked before each request and the most expensive one comes last, so a run should normally finish, but there is almost no margin. A limit of $0.80 is safer.

Price hints in the interface were updated to $0.30, $0.40 and $0.55. For the standard and deep modes these are estimates.

The stage itself spent about **$3.08** on Claude.

## Limits of this testing

- 6 topics of 14 were rebuilt, all in quick mode. E02 and M01 came first, and the prompts and the number check changed after them. E03 and M02 were built with the final version.
- There were few repeats, so “all caught” does not mean 100% reliability.
- The context cases are short and invented. Real pages are harder.
- Recorded answers will not reveal a change in model behaviour. The paid test exists for that.

## Repeating it

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Paid, about $0.01 and about $0.33:

```powershell
$env:RUN_LIVE_TESTS = "1"; .\.venv\Scripts\python.exe -m pytest tests/test_live.py
```

```powershell
.\.venv\Scripts\python.exe -m evals.run_gaps E02 M01 E03 G02
```

The last command needs the pages from earlier runs in `data/evals/`, which are not in Git.

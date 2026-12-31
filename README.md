# hermes-evals

Hermes Agent writes notes to itself after a task and reads them on later ones. I wanted to know whether that makes it better at the job.

On spreadsheet tasks the notes made no measurable difference, and they made every run more expensive. On a tool it had never seen, they helped only when Hermes was told what was wrong with its reports, and not in every run.

![Pass rate on 40 new tasks after 0, 10, 20 and 30 practice tasks, with wide overlapping intervals](results/figures/held_out_curve.png)

## What I did

Hermes worked through 30 spreadsheet tasks and updated its notes after each one. I froze copies of the notes along the way, then gave each copy to a fresh Hermes and tested it on 40 tasks it had not seen. The model, tools and prompt stayed the same.

| | No notes | Notes after 30 tasks |
|---|---|---|
| New tasks passed | 62.5% | 68.8% |
| Tokens per run | 24,144 | 39,468 |

The difference in pass rate is within the noise (95% interval from 1 point worse to 14 points better). The notes only ever grew, from 1.2 kB to 16.3 kB, and every later run had to read them. This is one model and one learning run, so a small gain could still exist.

## A second test

I then invented a reporting tool that no model could have seen in training, with rules that its documentation does not mention. Hermes did 30 practice reports, and I tested its notes on 60 new ones. I repeated the practice three times for each condition.

| | New tasks passed |
|---|---|
| No notes | 23% |
| Own notes, no feedback | 23% |
| Own notes, with feedback on each practice report | 41% |
| Correct notes, given to it | 100% |

With feedback, two of the three runs reached 50% and the third stayed at 23%, so the gain is not certain (95% interval from 0 to 35 points). The tool also changed its format near the end of practice. None of the notes picked that up, so every report that needed the new format failed.

This replaces an earlier version of the test, where the notes seemed to make Hermes worse. That version had design faults, including instructions that contradicted one of the hidden rules. [Details of both versions](docs/STUDY.md#a-second-test-on-an-invented-tool).

## Check the numbers

This rebuilds the results from the saved runs, without calling a model.

```bash
uv run --with matplotlib --with openpyxl python analysis.py --out check
```

The [full study](docs/STUDY.md) covers the design, all the comparisons and how to run it again.
